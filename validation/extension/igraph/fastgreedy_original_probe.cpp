#include <igraph.h>
#include <cmath>
#include <iostream>
int main() {
 const long input[3][8]={{0,1,1,2,2,0},{0,1,1,2,2,3,3,0},{}};
 const int lengths[3]={6,8,0}, sizes[3]={3,4,3};
 std::cout<<"[";
 for(int test=0;test<3;++test) {
  igraph_vector_int_t edges,membership,selected;
  igraph_vector_t modularity;
  igraph_matrix_int_t merges;
  igraph_vector_int_init(&edges,lengths[test]);
  for(int i=0;i<lengths[test];++i)VECTOR(edges)[i]=input[test][i];
  igraph_vector_int_init(&membership,0);igraph_vector_int_init(&selected,0);
  igraph_vector_init(&modularity,0);igraph_matrix_int_init(&merges,0,0);
  igraph_t graph;igraph_create(&graph,&edges,sizes[test],false);
  if(igraph_community_fastgreedy(&graph,nullptr,&merges,&modularity,&membership))return 2;
  const auto step=igraph_vector_which_max(&modularity);
  if(igraph_community_to_membership(&merges,sizes[test],step,&selected,nullptr))return 3;
  if(test)std::cout<<",";
  std::cout<<"{\"case\":"<<test<<",\"modularity\":[";
  for(igraph_int_t i=0;i<igraph_vector_size(&modularity);++i) {
   if(i)std::cout<<",";
   if(std::isfinite(VECTOR(modularity)[i]))std::cout<<VECTOR(modularity)[i];else std::cout<<"null";
  }
  std::cout<<"],\"selected_step\":"<<step<<",\"shortcut_membership\":[";
  for(int i=0;i<sizes[test];++i){if(i)std::cout<<",";std::cout<<VECTOR(membership)[i];}
  std::cout<<"],\"trajectory_membership\":[";
  for(int i=0;i<sizes[test];++i){if(i)std::cout<<",";std::cout<<VECTOR(selected)[i];}
  std::cout<<"]}";
  igraph_destroy(&graph);igraph_matrix_int_destroy(&merges);igraph_vector_destroy(&modularity);
  igraph_vector_int_destroy(&membership);igraph_vector_int_destroy(&selected);igraph_vector_int_destroy(&edges);
 }
 std::cout<<"]\n";
}
