"""Thin pinned nx-cugraph calls with independent defining-equation checks."""
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path
from ..contracts import AlgorithmOutput, Parameter as P
from ..exceptions import BackendUnavailable, ConvergenceError, GraphMineError, UnsupportedProblem
from ..ports import OUTPUT_PORTS
from ..registry import register
from ._common import scores, vertex_rows

from .nx_cugraph_links import MEASURES, links

SOURCE_COMMIT = '1785947964424a0de187362af1a2c9b51a170c90'

PROFILE_LIMITS = {
    "link-prediction": {"scoring_measure": {"choices": list(MEASURES)},
                        "method_parameters": {"json_schema": {"type": "object", "maxProperties": 0}}},
    'eigenvector-centrality':{'max_iterations':{'nullable':False}},
    'katz-centrality':{'baseline_mode':{'choices':['uniform']},'max_iterations':{'nullable':False},'alpha':{'note':'alpha times maximum incoming strength must be <1; conservative contraction certificate'}},
    'community-detection':{'quality_function':{'choices':['modularity']},'solution_quality':{'choices':['heuristic']},
                           'method':{'choices':['objective_optimization', 'louvain', 'leiden']},
                           'seed':{'minimum':0, 'maximum':2147483647, 'note':'Louvain requires 0'},
                           },
    'edge-betweenness-centrality':{'weight_mode':{'choices':['unweighted']}},
}

@lru_cache(maxsize=1)
def verify_source():
    import nx_cugraph
    import pylibcugraph
    root=Path(nx_cugraph.__file__).parent.parent
    lock=json.loads((Path(__file__).parents[1]/'upstream/nx_cugraph/PROVENANCE.json').read_text())
    if nx_cugraph.__git_commit__ != SOURCE_COMMIT or pylibcugraph.__git_commit__ != lock['native_dependency_commit']:
        raise BackendUnavailable('Install the pinned graphmine[gpu] nx-cugraph and pylibcugraph packages')
    for name,expected in lock['source_files'].items():
        source=root/name
        if not source.is_file() or hashlib.sha256(source.read_bytes()).hexdigest()!=expected:
            raise BackendUnavailable('Pinned nx-cugraph source differs: '+name)
    return SOURCE_COMMIT

def shared(problem,function,quality='exact'):
    from ..catalog import packaged_catalog
    card=next(c for c in packaged_catalog()['problems'] if c['id']==problem)
    OUTPUT_PORTS.setdefault(problem,{name:spec['type'] for name,spec in card['output_ports'].items()})
    parameters={k:P(**{a:b for a,b in v.items() if a in P.__dataclass_fields__}) for k,v in card['parameters'].items()}
    if 'max_iterations' in parameters:parameters['max_iterations']=P('integer',1000,minimum=1)
    return register(id=problem,backend='nx-cugraph',library='nx-cugraph-cu12',topic_id=card['topic_id'],
                    family=card['family'],title=card['title'],description=card['description'],parameters=parameters,quality=quality)(function)

def components(graph, args, work, backend):
    from .nx_cugraph_components import components as solve
    return solve(graph, args, work, backend)


shared("connected-components", components)


def induced(graph, args, work, backend):
    from .nx_cugraph_induced import induced as solve
    return solve(graph, args, work, backend)


shared("induced-subgraph", induced)
shared("link-prediction", links, quality="numerical")


def directed(graph,args):
    mode=args.get('direction_mode','incoming');weighted=args.get('weight_mode','unweighted')=='edge_weight'
    g=graph.to_networkx(direction='undirected' if mode=='undirected_projection' else 'preserve',
                        parallel_edges='sum',self_loops='drop',weighted=weighted,nonnegative=True)
    if mode=='outgoing' and g.is_directed():g=g.reverse(copy=True)
    g.remove_edges_from([(u,v) for u,v,d in g.edges(data=True) if d['weight']==0])
    return g

def gpu_graph(g):
    # Prevent upstream's NetworkX conversion default from truncating strengths to float32.
    import nx_cugraph as ncg
    import numpy as np
    return ncg.from_networkx(g,edge_attrs={'weight':1},edge_dtypes=np.float64,use_compat_graph=False)

def incoming(g,values):
    result=dict.fromkeys(g,0.)
    for u,v,d in g.edges(data=True):
        result[v]+=values[u]*d['weight']
        if not g.is_directed():result[u]+=values[v]*d['weight']
    return result

def checked_call(function,*args,**kwargs):
    import networkx as nx
    try:return function(*args,**kwargs)
    except nx.PowerIterationFailedConvergence as exc:raise ConvergenceError(str(exc)) from exc
    except nx.NetworkXException as exc:raise GraphMineError(str(exc)) from exc

def eigenvector(graph,args,work,backend):
    import nx_cugraph as ncg
    import numpy as np
    g=directed(graph,args);work.tick(len(g)+g.number_of_edges())
    if not g or not g.number_of_edges():raise UnsupportedProblem('nx-cugraph eigenvector profile requires a nonempty graph with positive edges')
    if args['tolerance']<=0:raise GraphMineError('tolerance must be positive')
    values=checked_call(ncg.eigenvector_centrality,gpu_graph(g),max_iter=args['max_iterations'],tol=args['tolerance']/10,weight='weight',dtype=np.float64)
    values={v:float(values[v]) for v in g}
    product=incoming(g,values);norm=sum(x*x for x in values.values());eigenvalue=sum(values[v]*product[v] for v in g)
    residual=max(abs(product[v]-eigenvalue*values[v]) for v in g)
    if any(not math.isfinite(x) or x<0 for x in values.values()) or abs(norm-1)>max(1e-10,args['tolerance']) or residual>args['tolerance']*max(1,abs(eigenvalue)):
        raise ConvergenceError('nx-cugraph eigenvector failed independent normalized residual check')
    work.output(len(g));return scores(graph,values,diagnostics={'eigenvalue':eigenvalue,'residual':residual,'solver':'nx_cugraph.eigenvector_centrality'})
shared('eigenvector-centrality',eigenvector)

def katz(graph,args,work,backend):
    import nx_cugraph as ncg
    import numpy as np
    g=directed(graph,args);work.tick(len(g)+g.number_of_edges())
    if args['tolerance']<=0 or args['beta']<=0:raise GraphMineError('tolerance and beta must be positive')
    if args['baseline_mode']!='uniform':raise UnsupportedProblem('Pinned nx-cugraph ignores vector beta; this profile supports uniform baseline only')
    strengths=incoming(g,dict.fromkeys(g,1.))
    if args['alpha']*max(strengths.values(),default=0)>=1:raise UnsupportedProblem('This Katz profile requires alpha times maximum incoming strength <1')
    baseline={v:args['beta']+(args['alpha']*strengths[v] if args['baseline_mode']=='neighbor_offset' else 0) for v in g}
    values=checked_call(ncg.katz_centrality,gpu_graph(g),alpha=args['alpha'],beta=args['beta'],normalized=True,
        max_iter=args['max_iterations'],tol=args['tolerance']/(10*max(1,len(g))),weight='weight',dtype=np.float64)
    values={v:float(values[v]) for v in g};product=incoming(g,values)
    delta={v:values[v]-args['alpha']*product[v] for v in g};den=sum(x*x for x in delta.values())
    scale=sum(delta[v]*baseline[v] for v in g)/den if den else 1
    residual=max((abs(scale*delta[v]-baseline[v]) for v in g),default=0)
    if (g and abs(sum(x*x for x in values.values())-1)>max(1e-10,args['tolerance'])) or scale<=0 or any(not math.isfinite(x) or x<0 for x in values.values()) or residual>args['tolerance']*max(1,abs(scale)):
        raise ConvergenceError('nx-cugraph Katz failed independent scaled fixed-point check')
    work.output(len(g));return scores(graph,values,diagnostics={'raw_scale':scale,'residual':residual,'solver':'nx_cugraph.katz_centrality'})
shared('katz-centrality',katz)

def hits(graph,args,work,backend):
    import nx_cugraph as ncg
    import numpy as np
    g=graph.to_networkx(direction='preserve',parallel_edges='collapse',self_loops='drop',weighted=False)
    if args['tolerance']<=0:raise GraphMineError('tolerance must be positive')
    if g and not g.number_of_edges():raise UnsupportedProblem('HITS is undefined for a nonempty edgeless graph')
    work.tick(len(g)+g.number_of_edges())
    hubs,authorities=checked_call(ncg.hits,gpu_graph(g),max_iter=args['max_iterations'],tol=args['tolerance']/10,nstart=dict.fromkeys(g,1.),normalized=True,weight='weight',dtype=np.float64)
    hubs={v:float(hubs[v]) for v in g};authorities={v:float(authorities[v]) for v in g}
    av=incoming(g,hubs);hv=incoming(g.reverse(copy=False) if g.is_directed() else g,authorities)
    residual=0
    if g:
        htotal,atotal=sum(hv.values()),sum(av.values())
        if htotal<=0 or atotal<=0:raise ConvergenceError('HITS returned no positive singular vector')
        residual=max(max(abs(hubs[v]-hv[v]/htotal),abs(authorities[v]-av[v]/atotal)) for v in g)
        if any(not math.isfinite(x) or x<0 for values in [hubs,authorities] for x in values.values()) or max(abs(sum(hubs.values())-1),abs(sum(authorities.values())-1),residual)>args['tolerance']:
            raise ConvergenceError('nx-cugraph HITS failed independent residual check')
    values={'hubs':vertex_rows(graph,hubs,'score'),'authorities':vertex_rows(graph,authorities,'score')};work.output(2*len(g))
    return AlgorithmOutput(values,{k:{'type':'vertex_scores','value':v,'complete':True} for k,v in values.items()},quality='numerical',diagnostics={'residual':residual,'solver':'nx_cugraph.hits'})
shared('hits',hits)

def community(graph,args,work,backend):
    import nx_cugraph as ncg
    import networkx as nx
    import numpy as np
    from .partitioning import _assignment_output
    if args["method"] == "leiden":
        from .python_leiden import leiden
        return leiden(graph, args, work, gpu=True)
    if args.get("num_communities") is not None:
        raise UnsupportedProblem("nx-cugraph Louvain does not accept num_communities")
    if args["method"] not in ("objective_optimization", "louvain") or args["quality_function"] != "modularity" or args["solution_quality"] != "heuristic":
        raise UnsupportedProblem('nx-cugraph Louvain supports heuristic modularity objective optimization only')
    if args['seed']!=0:raise UnsupportedProblem('Pinned nx-cugraph Louvain ignores seed; only default0 is accepted without a reproducibility guarantee')
    if args['resolution']<=0:raise GraphMineError('resolution must be positive')
    g=graph.to_networkx(direction='require_undirected',parallel_edges='sum' if args['weight_mode']=='edge_weight' else 'collapse',self_loops='drop',weighted=args['weight_mode']=='edge_weight',nonnegative=True)
    g.remove_edges_from([(u,v) for u,v,d in g.edges(data=True) if d['weight']==0]);work.tick(len(g)+g.number_of_edges())
    parts=checked_call(ncg.community.louvain_communities,gpu_graph(g),weight='weight',resolution=args['resolution'],seed=0,dtype=np.float64)
    parts=sorted((set(part) for part in parts),key=lambda p:min(p));flat=[v for p in parts for v in p]
    if len(flat)!=len(g) or set(flat)!=set(g):raise GraphMineError('Louvain partition omitted or duplicated vertices')
    score=nx.community.modularity(g,parts,weight='weight',resolution=args['resolution'],backend='networkx') if g.size(weight='weight') else 0.
    out=_assignment_output(graph,parts,{'community_count':len(parts),'quality_score':score,'quality_function':'modularity','optimal':False},quality='approximate',diagnostics={'solver':'nx_cugraph.louvain_communities','seed_used':False,'quality_score_checked':True})
    out.data['community_by_vertex']=[{'vertex':r['vertex'],'community':r['part']} for r in out.data['partition_assignment']];work.output(2*len(g));return out
shared('community-detection',community,'approximate')

OUTPUT_PORTS.setdefault('edge-betweenness-centrality',{'scores':'edge_scores'})
@register(id='edge-betweenness-centrality',backend='nx-cugraph',library='nx-cugraph-cu12',topic_id='edge_betweenness_centrality',family='importance',title='Edge betweenness centrality',
    description='Exact Brandes edge betweenness on a directed or undirected simple graph. Drop loops, collapse parallel edges with minimum positive length; return original typed endpoint IDs. Weighted normalization follows NetworkX; no sampling.',
    parameters={'normalized':P('boolean',True),'weight_mode':P('string','unweighted',choices=('unweighted','edge_weight'))})
def edge_betweenness(graph,args,work,backend):
    import nx_cugraph as ncg
    if args['weight_mode']!='unweighted':raise UnsupportedProblem('nx-cugraph edge betweenness supports unweighted paths only')
    g=graph.to_networkx(direction='preserve',parallel_edges='collapse',self_loops='drop',weighted=False);work.tick(len(g)+g.number_of_edges())
    values=checked_call(ncg.edge_betweenness_centrality,g,k=None,normalized=args['normalized'],weight=None)
    rows=[{'source':graph.vertex_id(u),'target':graph.vertex_id(v),'score':float(x)} for (u,v),x in sorted(values.items())];work.output(len(rows))
    return AlgorithmOutput({'scores':rows},{'scores':{'type':'edge_scores','value':rows,'complete':True}},quality='exact')
