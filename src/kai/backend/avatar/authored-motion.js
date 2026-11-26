import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { VRMAnimationLoaderPlugin, createVRMAnimationClip } from '@pixiv/three-vrm-animation';

const FILES = ['standing_idle', 'walk_loop', 'sit_down', 'seated_idle', 'stand_up'];
const smooth = t => { t = Math.max(0, Math.min(1,t)); return t*t*(3-2*t); };

// This layer owns the body pose and local pelvis translation. Navigation owns
// the scene root; gaze and prop gestures retain their existing separate layers.
export function createAuthoredMotion(avatar, fetchImpl) {
  let rig = null, clips = null, generation = 0, phase = '', elapsed = 0;
  let clock = 0, walkClock = 0, blendTime = 0;
  let previous = new Map(), last = new Map();
  let hips = null, hipsRest = null;
  let wasBusy = false, armTime = 1;
  const armPose = new Map(), releasePose = new Map();
  const q = new THREE.Quaternion(), v = new THREE.Vector3();
  async function load(vrm) {
    const ticket = ++generation;
    rig = vrm; hips = vrm.humanoid.getNormalizedBoneNode('hips');
    hipsRest = hips?.position.clone(); clips = null; phase = ''; last.clear(); previous.clear();
    clock = walkClock = elapsed = blendTime = 0;
    wasBusy = false; armTime = 1; armPose.clear(); releasePose.clear();
    try {
      const response = await fetchImpl('/avatar/clips/authored-index.json', {credentials:'same-origin'});
      if (!response.ok) return;
      const index = await response.json();
      if (index.version !== 1 || index.avatar !== 'manuka') return;
      const loader = new GLTFLoader().register(p => new VRMAnimationLoaderPlugin(p));
      const loaded = {};
      for (const name of FILES) {
        const file = index.clips?.[name];
        if (typeof file !== 'string' || !/^[a-zA-Z0-9_-]+\.vrma$/.test(file)) return;
        const gltf = await loader.loadAsync('/avatar/clips/'+file);
        const animation = gltf.userData.vrmAnimations?.[0];
        if (!animation) return;
        const clip = createVRMAnimationClip(animation, vrm);
        const tracks = [];
        for (const track of clip.tracks) {
          const dot = track.name.lastIndexOf('.');
          const bone = vrm.scene.getObjectByName(track.name.slice(0,dot));
          const property = track.name.slice(dot+1);
          if (!bone || !['quaternion','position'].includes(property)) continue;
          const boneName = Object.keys(vrm.humanoid.humanBones).find(
            key => vrm.humanoid.getNormalizedBoneNode(key) === bone);
          if (!boneName || /head|neck|eye/i.test(boneName)) continue;
          if (property === 'position' && boneName !== 'hips') continue;
          tracks.push({bone,property,sample:track.createInterpolant(),
            arm:/shoulder|arm|hand|thumb|index|middle|ring|little/i.test(boneName)});
        }
        if (!tracks.length || !(clip.duration > 0)) return;
        loaded[name] = {duration:clip.duration,tracks};
      }
      if (ticket === generation && avatar.vrm === vrm) clips = loaded;
    } catch (error) { console.warn('[kai-motion] authored clips unavailable', error); }
  }
  return {
    load,
    restore() {
      if (hips && hipsRest) hips.position.copy(hipsRest);
      if (clips) for (const track of clips.standing_idle.tracks)
        track.bone.userData.kaiAuthoredPose = false;
    },
    captureHands() {
      if (!clips) return;
      for (const track of clips.standing_idle.tracks) {
        if (track.arm) armPose.set(track.bone.uuid,track.bone.quaternion.clone());
      }
    },
    get ready() { return !!clips && rig === avatar.vrm; },
    get phase() { return phase; },
    apply(dt, {sit, sitting, distance, walking, handsBusy, reduced}) {
      if (!clips || rig !== avatar.vrm || reduced) return false;
      dt = Math.max(0, Math.min(.05, dt)); clock += dt;
      if (wasBusy && !handsBusy) {
        armTime = 0; releasePose.clear();
        for (const [key,value] of armPose) releasePose.set(key,value.clone());
      }
      wasBusy = handsBusy; armTime += dt;
      walkClock += Math.max(0,distance) / .4;
      const next = sit > .001 && sit < .999 ? (sitting ? 'sit_down' : 'stand_up')
        : sit >= .999 ? 'seated_idle' : walking ? 'walk_loop' : 'standing_idle';
      if (next !== phase) {
        phase = next; elapsed = 0; blendTime = 0;
        previous = new Map([...last].map(([key,value]) => [key,value.clone()]));
      }
      elapsed += dt; blendTime += dt;
      const clip = clips[phase];
      const time = phase === 'sit_down' ? sit*clip.duration
        : phase === 'stand_up' ? (1-sit)*clip.duration
        : phase === 'walk_loop' ? walkClock%clip.duration : clock%clip.duration;
      const blend = smooth(blendTime/.28);
      for (const track of clip.tracks) {
        if (track.arm && handsBusy) continue;
        const key = track.bone.uuid+'.'+track.property;
        const value = track.property === 'position' ? v : q;
        value.fromArray(track.sample.evaluate(Math.min(time,clip.duration)));
        let from = previous.get(key);
        if (!from) { from = track.bone[track.property].clone(); previous.set(key,from); }
        if (from && blend < 1) {
          if (track.property === 'position') value.lerpVectors(from,value,blend);
          else value.slerpQuaternions(from,value,blend);
        }
        const released = track.arm && releasePose.get(track.bone.uuid);
        if (released && armTime < .45 && track.property === 'quaternion')
          value.slerpQuaternions(released,value,smooth(armTime/.45));
        track.bone[track.property].copy(value);
        track.bone.userData.kaiAuthoredPose = true;
        last.set(key,value.clone());
      }
      return true;
    },
  };
}
