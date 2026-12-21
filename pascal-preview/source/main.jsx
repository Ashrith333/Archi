import React,{Suspense,useEffect,useState} from 'react';
import {createRoot} from 'react-dom/client';
import {Viewer} from '@pascal-app/viewer';
import {OrbitControls,useGLTF} from '@react-three/drei';
const url=new URL('sample.glb',document.baseURI).href;
function Model({cut}){const {scene}=useGLTF(url);useEffect(()=>{scene.traverse(n=>{if(/^L2_(South|North|West|East)$/.test(n.name)||n.name==="DOOR_TO_MOVE") n.visible=!cut;});},[scene,cut]);return <primitive object={scene}/>;}
class Fallback extends React.Component{
 state={failed:false};
 static getDerivedStateFromError(){return {failed:true};}
 render(){return this.state.failed?<p className="fallback">The 3D viewer could not start on this device. The original IFC is still available below.</p>:this.props.children;}
}
function App(){const[ready,set]=useState(false);const[cut,sett]=useState(false);return <Fallback><div className="frame"><Viewer renderContext="viewer" selectionManager="custom" useBvh={false} daylight={false} disablePostFx maxFps={24} onSceneReadyChange={set}><Suspense fallback={null}><Model cut={cut}/></Suspense><OrbitControls target={[0,2.4,0]} minDistance={4} maxDistance={30}/></Viewer></div><button className="cut" type="button" aria-pressed={cut} onClick={()=>sett(!cut)}>{cut?"Show upper walls":"Reveal stair opening"}</button><div className="status" role="status">{ready?'Drag to rotate · pinch or scroll to zoom':'Loading 3D preview…'}</div></Fallback>;}
createRoot(document.getElementById('viewer')).render(<App/>);
