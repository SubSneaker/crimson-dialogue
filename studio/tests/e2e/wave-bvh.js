// A small made-up animation file (.bvh, names as Mixamo gives them): a person who stands, lifts the right arm and waves.
'use strict';
const BONES = [            // name, parent, place from the parent in cm
  ['Hips', null, [0, 100, 0]], ['Spine', 'Hips', [0, 10, 0]], ['Spine1', 'Spine', [0, 12, 0]], ['Spine2', 'Spine1', [0, 12, 0]], ['Neck', 'Spine2', [0, 16, 0]], ['Head', 'Neck', [0, 10, 0]],
  ['LeftShoulder', 'Spine2', [5, 12, 0]], ['LeftArm', 'LeftShoulder', [12, 0, 0]], ['LeftForeArm', 'LeftArm', [28, 0, 0]], ['LeftHand', 'LeftForeArm', [26, 0, 0]],
  ['RightShoulder', 'Spine2', [-5, 12, 0]], ['RightArm', 'RightShoulder', [-12, 0, 0]], ['RightForeArm', 'RightArm', [-28, 0, 0]], ['RightHand', 'RightForeArm', [-26, 0, 0]],
  ['LeftUpLeg', 'Hips', [9, -4, 0]], ['LeftLeg', 'LeftUpLeg', [0, -44, 0]], ['LeftFoot', 'LeftLeg', [0, -44, 0]], ['LeftToeBase', 'LeftFoot', [0, -6, 14]],
  ['RightUpLeg', 'Hips', [-9, -4, 0]], ['RightLeg', 'RightUpLeg', [0, -44, 0]], ['RightFoot', 'RightLeg', [0, -44, 0]], ['RightToeBase', 'RightFoot', [0, -6, 14]]];
function waveBvh(seconds = 2) {
  const out = ['HIERARCHY'], order = [];
  const put = (name, deep) => {
    const b = BONES.find(x => x[0] === name), tab = '  '.repeat(deep), kids = BONES.filter(x => x[1] === name); order.push(name);
    out.push(`${tab}${b[1] ? 'JOINT' : 'ROOT'} mixamorig:${name}`, `${tab}{`, `${tab}  OFFSET ${b[2].join(' ')}`, `${tab}  CHANNELS ${b[1] ? '3' : '6 Xposition Yposition Zposition'} Zrotation Xrotation Yrotation`);
    for (const k of kids) put(k[0], deep + 1);
    if (!kids.length) out.push(`${tab}  End Site`, `${tab}  {`, `${tab}    OFFSET 0 5 0`, `${tab}  }`);
    out.push(`${tab}}`);
  };
  put('Hips', 0);
  const n = Math.round(seconds * 30) + 1; out.push('MOTION', `Frames: ${n}`, 'Frame Time: 0.0333333');
  for (let i = 0; i < n; i++) {
    const t = i / 30, up = Math.min(1, t * 2), turn = { RightArm: -60 * up, RightForeArm: -30 + 25 * Math.sin(t * 9), LeftArm: -75 };
    out.push(order.map(b => (b === 'Hips' ? '0 100 0 ' : '') + `${(turn[b] || 0).toFixed(3)} 0 0`).join(' '));
  }
  return Buffer.from(out.join('\n') + '\n');
}
module.exports = { waveBvh };
