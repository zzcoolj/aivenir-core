// Explicit paths for this recording format; never search another source or a future step.
export const initializationFields:Record<string,[string,string]>={
  query:["Search query","Actual search query composed from the question, included scope, and starting date."],
  sources:["Sources","The selection step lists accepted results. The reading step records the bodies sent to extraction."],
  background:["User background","Optional text. A nonempty value is processed and reviewed as source U1."],
  brief:["Brief","The confirmed question, scope, dates, and check interval. The excluded scope can be empty."],
  question:["Question","The user question contributes to the query along with the included scope and starting date."],
  scope:["Research scope","include defines the scope and exclude lists optional exclusions."],
  as_of:["Starting date","Search uses publication dates and excludes results outside the starting-date boundary."],
  source:["Current source","The current passage. source_chunk locates it in the full article."],
  source_chunk:["Passage range","index starts at one. start and end are character offsets with an exclusive end. source_chars is the full length."],
  candidates:["Knowledge candidates","The extracted nodes and edges with source quotations before review."],
  nodes:["Knowledge nodes","Extraction returns candidates. The assembled graph contains knowledge and Evidence nodes."],
  edges:["Knowledge relations","The saved graph includes reviewed relations with valid endpoints and citations."],
  quote:["Exact quote","The exact source passage that supports a candidate. Expand its record to inspect the quote."],
  decisions:["Review decisions","The model records accept or reject with a reason for each candidate."],
  accepted_ids:["Accepted IDs","IDs the program kept. The review record also retains rejected items and their reasons."],
  accepted:["Accepted candidates","Reviewed input to the merge step."],
  evidence:["Evidence","Merge receives source metadata and accepted excerpts. Evidence nodes also retain text and review records."],
  node_groups:["Node groups","Proposed groups of equivalent reviewed nodes. The merge combines existing content and citations."],
  uncertainties:["Inquiries","The program assigns stable IDs and an open status to the proposed inquiries. The list can be empty."],
  knowledge_graph:["Knowledge graph","Initialization knowledge graph with nodes, relations, and source evidence."],
  initialization:["Initialization","The confirmed brief, knowledge graph, and inquiries. Saved as project linear_input."],
  name:["Project name","The draft name is submitted with initialization when saving a project."],
};
type Match={path:string;value:unknown};
type Stage={phase:string;title:string;input:unknown;output:unknown};
function at(root:unknown,path:string):unknown{
  let value=root;
  for(const key of path.split('.').filter(Boolean)){
    if(!value||typeof value!=="object"||!Object.hasOwn(value,key))return undefined;
    value=(value as Record<string,unknown>)[key];
  }
  return value;
}
export function stageFields(stage:Stage):Record<string,Match[]>{
  const result:Record<string,Match[]>={};
  function bind(name:string,side:"input"|"output",path=""){
    const value=at(stage[side],path);
    if(value!==undefined)(result[name]??=[]).push({path:side+(path?'.'+path:''),value});
  }
  switch(stage.phase){
    case "Task form":
      bind("brief","output","brief");bind("background","output","background");break;
    case "Input validation":
      bind("brief","input","brief");bind("background","input","background");
      bind("brief","output","brief");bind("background","output","background");break;
    case "Run one search":bind("query","input","query");bind("sources","output");break;
    case "Select sources":bind("sources","input");bind("sources","output");break;
    case "Read source text":bind("sources","output");break;
    case "Extract passages":
      bind("brief","input","brief");bind("source","input","source");bind("source_chunk","input","source.source_chunk");bind("nodes","output","nodes");bind("edges","output","edges");break;
    case "Review passages":
      for(const key of ["brief","source","candidates"])bind(key,"input",key);
      bind("source_chunk","input","source.source_chunk");bind("decisions","output","decisions");break;
    case "Accepted candidates":bind("accepted_ids","output","accepted_ids");bind("candidates","output","extraction");break;
    case "Merge candidates":
      for(const key of ["brief","accepted","evidence"])bind(key,"input",key);
      for(const key of ["node_groups","uncertainties","name"])bind(key,"output",key);break;
    case "Validate and preview":
      bind("initialization","output");
      for(const key of ["brief","knowledge_graph","uncertainties"])bind(key,"output",key);break;
    case "Save":
      bind("name","input","name");bind("initialization","input","initialization");bind("initialization","output","linear_input");break;
  }
  // These are explicit subpaths of the brief already present in this execution.
  for(const match of result.brief||[]){
    for(const key of ["question","scope","as_of"]){
      const value=at(match.value,key);
      if(value!==undefined)(result[key]??=[]).push({path:match.path+'.'+key,value});
    }
  }
  return result;
}
