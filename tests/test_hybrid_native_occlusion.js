const assert=require('node:assert/strict');
const {meshOcclusion}=require('../ezcad/hybrid-region.js');
const vs=[[0,0,3],[10,0,3],[0,10,3],[0,0,9],[10,0,9],[0,10,9]];
const ts=[[0,1,2],[3,4,5]];
assert.equal(meshOcclusion(vs,ts,[{face_start:0,face_count:1}],2,2,1),3);
assert.equal(meshOcclusion(vs,ts,[{face_start:0,face_count:1}],2,2,5),5);
assert.equal(meshOcclusion(vs,ts,[{face_start:0,face_count:1}],20,20,1),1);
assert.equal(meshOcclusion(vs,ts,[{face_start:0,face_count:1},{face_start:1,face_count:1}],2,2,1),9);
console.log('4 hybrid native occlusion assertions passed');
