"use strict";
// node --test tests/test_measured_l_move_language.js
const test=require("node:test"),assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm");
const {join}=require("node:path");
const file=join(__dirname,"..","archi","measured_l_v2_browser.js");
const dom={hidden:false,dataset:{},setAttribute(){}};
const scope=vm.createContext({location:{pathname:"/measured-l-v2/workspace"},document:{getElementById:()=>dom}});
vm.runInContext(fs.readFileSync(file,"utf8"),scope);
const resolve=scope.measuredMoveTarget;
const review=(axis,centerline_mm,revision=2,exterior_locked=true)=>({revision,exterior_locked,partition:{axis,centerline_mm}});

test("exact signed local displacement or absolute coordinate for one saved partition",()=>{
  const y=review("x",4990),x=review("y",2310);
  for(const [s,expected] of [
    ["Move the partition 80 mm along +Y",5070],
    ["Could you shift P01 by 8 cm along +y?",5070],
    ["Please move partition P01 0.08 m along -Y.",4910],
    ["Move P01 to Y 5070 mm",5070],
    ["Move the partition to Y 5.070 m.",5070],
    ["Move P01 to y 499.2 cm",4992],
  ])assert.equal(resolve(s,y),expected,s);
  assert.equal(resolve("Move the partition 25 mm along -X",x),2285);
  assert.equal(resolve("Move P01 to X 2.28 m",x),2280);
});

test("no invented reference, rounding, axis, signed direction, or unsupported command",()=>{
  const reviewY=review("x",4990);
  for(const s of [
    "Slide the partition up a bit", "Move it 80 mm along +Y", "Move P02 80 mm along +Y",
    "Move the partition 80 north", "Move P01 80 mm north", "Move P01 80 mm along Y",
    "Move P01 80 along +Y", "Move P01 to 5070 mm", "Move P01 80 mm along +X",
    "Move P01 to X 5070 mm", "Move P01 0.1 mm along +Y", "Move P01 4 inches along +Y",
    "Move P01 0 mm along +Y", "Move P01 to Y 4990 mm", "Move P01 5000 mm along -Y",
    "Do not move P01 80 mm along +Y", "Move P01 80 mm along +Y then widen the window",
    "Move P01 80 mm along +Y\n", "Move P01 80 mm along +Y on level 2",
  ])assert.throws(()=>resolve(s,reviewY),/Specify P01|can move only|Use a positive|Choose a different/,s);
  for(const record of [review("x",4990,1),review("x",4990,3),review("x",4990,2,false),{revision:2},null])
    assert.throws(()=>resolve("Move the partition 80 mm along +Y",record),/revision 2/);
});
