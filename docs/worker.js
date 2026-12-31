// The UI stays responsive while Python and SQLite run in a dedicated worker.
const cdn = 'https://cdn.jsdelivr.net/pyodide/v0.27.7/full/';
let ready;
async function init() {
  importScripts(cdn + 'pyodide.js');
  const py = await loadPyodide({indexURL: cdn});
  await py.loadPackage('sqlite3');
  const files = await (await fetch('./engine.json')).json();
  py.FS.mkdir('tracelens');
  for (const [name, code] of Object.entries(files)) py.FS.writeFile('tracelens/' + name, code);
  py.runPython('from tracelens.store import connect\nfrom tracelens.agent import run\nfrom tracelens.desk import Desk\nimport json\ndb=connect()\ndesk=Desk(db)');
  return py;
}
self.onmessage = async ({data}) => {
  try {
    const py = await (ready ??= init());
    if(typeof data==='string'){
      py.globals.set('question',data);
      self.postMessage(JSON.parse(py.runPython('json.dumps(run(db,question))')));
    }else{
      py.globals.set('request_json',JSON.stringify(data));
      const response=py.runPython(`
try:
    result=desk.dispatch(json.loads(request_json),simulate=True)
except ValueError as err:
    result={"error":str(err)}
json.dumps(result)`);
      self.postMessage(JSON.parse(response));
    }
  } catch (err) {
    console.error(err);
    self.postMessage({status:'error'});
  }
};
