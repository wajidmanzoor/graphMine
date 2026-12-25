"""Record-preserving conversions around unchanged NetworkX query entry points."""
from copy import deepcopy
from itertools import product

from ..contracts import AlgorithmOutput, Parameter as P
from ..exceptions import GraphMineError, UnsupportedProblem
from ..graph import Graph
from ._networkx import shared
from .queries import _index, _matches, _filtered_edges, _collect, _result, _port, validate_query_input


def _graph(graph,args,work):
    import networkx as nx
    validate_query_input(graph,args)
    g=nx.MultiDiGraph()
    g.add_nodes_from(graph.node_ids)
    for e in _filtered_edges(graph,args,work):
        u,v=e['source'],e['target'];direction=args['direction'] if graph.directed else 'both'
        if direction in {'out','both'}:g.add_edge(u,v,key=e['id'])
        if direction in {'in','both'}:g.add_edge(v,u,key=e['id'])
    return g


def neighbors(graph,args,work,backend):
    import networkx as nx
    g=_graph(graph,args,work)
    distances={v:d for d,layer in enumerate(nx.bfs_layers(g,[args['entity']])) if d<=args['hops'] for v in layer}
    rows,total,complete=_collect(({'vertex':v,'distance':distances[v]} for v in graph.node_ids if v in distances and (args['include_seed'] or v!=args['entity'])),args,work)
    return _result(rows,total,complete,{'vertices':_port('vertex_set',[r['vertex'] for r in rows],complete)})


shared('neighbors','networkx',neighbors,restrictions={'hops':P('integer',1,minimum=0)})


def common_neighbors(graph,args,work,backend):
    import networkx as nx
    if graph.directed and args['direction']!='both':raise UnsupportedProblem('NetworkX common_neighbors supports undirected/both-direction topology')
    g=nx.Graph(_graph(graph,args,work))
    if nx.number_of_selfloops(g):raise UnsupportedProblem('NetworkX common_neighbors excludes endpoints; this profile requires loopless input')
    shared_vertices=set(nx.common_neighbors(g,args['source'],args['target']))
    rows,total,complete=_collect(({'vertex':v} for v in graph.node_ids if v in shared_vertices),args,work)
    return _result(rows,total,complete,{'vertices':_port('vertex_set',[r['vertex'] for r in rows],complete)})


shared('common-neighbors','networkx',common_neighbors)


def query_paths(graph,args,work,backend):
    import networkx as nx
    g=_graph(graph,args,work);source,target=args['source'],args['target']
    def paths():
        if args['mode']=='all_simple':
            for path in nx.all_simple_edge_paths(g,source,target,cutoff=args['max_hops']):
                yield {'vertices':[source]+[v for _,v,_ in path],'edges':[k for _,_,k in path],'hops':len(path)}
        else:
            try:
                for path in nx.all_shortest_paths(g,source,target):
                    if len(path)-1>args['max_hops']:continue
                    for edges in product(*(tuple(g[u][v]) for u,v in zip(path,path[1:]))):
                        yield {'vertices':path,'edges':list(edges),'hops':len(edges)}
            except nx.NetworkXNoPath:return
    rows,total,complete=_collect(paths(),args,work)
    vertices={v for r in rows for v in r['vertices']};edges={v for r in rows for v in r['edges']}
    return _result(rows,total,complete,{'vertices':_port('vertex_set',[v for v in graph.node_ids if v in vertices],complete),
        'edges':_port('edge_ids',[e['id'] for e in graph.to_canonical()['edges'] if e['id'] in edges],complete)})


shared('query-paths','networkx',query_paths,restrictions={'max_hops':P('integer',3,minimum=0)})


def query_subgraph(graph,args,work,backend):
    import networkx as nx
    validate_query_input(graph,args);data=graph.to_canonical();g=nx.MultiDiGraph() if graph.directed else nx.MultiGraph()
    selected={v['id'] for v in data['vertices'] if _matches(v,args['vertex_filters'])}
    g.add_nodes_from(selected)
    for e in _filtered_edges(graph,args,work):
        if e['source'] in selected and e['target'] in selected:g.add_edge(e['source'],e['target'],key=e['id'])
    if args['mode']=='vertices':projected=g.subgraph(args['vertices'])
    elif args['mode']=='edges':projected=g.edge_subgraph(list(g.edges(keys=True)))
    else:
        # The neighborhood is computed before vertex filtering, as in the record contract.
        neighborhood=nx.ego_graph(_graph(graph,args,work),args['entity'],radius=args['hops'])
        projected=g.subgraph(neighborhood)
    ids={k for _,_,k in projected.edges(keys=True)}
    canonical={'graph':{**deepcopy(data['graph']),'id':f'query:{graph.fingerprint}'},
        'vertices':[deepcopy(v) for v in data['vertices'] if v['id'] in projected],
        'edges':[deepcopy(e) for e in data['edges'] if e['id'] in ids]}
    canonical=Graph(canonical).to_canonical()
    return AlgorithmOutput({'graph':canonical,'vertex_count':len(projected),'edge_count':len(ids)},
        {'graph':_port('graph',canonical),'vertices':_port('vertex_set',[v['id'] for v in canonical['vertices']]),'edges':_port('edge_ids',[e['id'] for e in canonical['edges']])})


shared('query-subgraph','networkx',query_subgraph,restrictions={'hops':P('integer',1,minimum=0)})
