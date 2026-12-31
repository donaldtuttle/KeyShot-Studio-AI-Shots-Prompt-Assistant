// Called against the unmodified, pinned Export Viewer in a fresh page.
async ({s, modelName, hdrName}) => {
  const v = window.viewer, T = v.THREE, m = v.models[0], V = T.Vector3;
  if (v.models.length !== 1 || !v.env.equirect || v.env.name !== v.CONFIG.defaultHDR)
    throw Error('Expected one model and the requested HDR. Refusing fallback lighting.');
  const key = key => window.dispatchEvent(new KeyboardEvent('keydown',{key}));
  const next = () => new Promise(resolve => requestAnimationFrame(resolve));
  v.physics.autoDrop = v.physics.enabled = false;
  v.select(m);
  v.resetToOrigin();
  v.deselect();
  if (!m.held || m.body) throw Error('Unable to hold placement');
  if (m.mixer) {key(' '); m.mixer.setTime(0);}
  m.name = m.root.name = modelName;
  v.env.name = hdrName;
  const rad = T.MathUtils.degToRad;
  const root = m.root;
  root.rotation.set(...s.rotation.map(rad), 'YXZ');
  root.position.set(0,0,0);
  root.updateMatrixWorld(true);
  const parts = [], materialNames = new Set();
  let vertices=0;
  root.traverseVisible(o => {
    if (!o.isMesh || !o.geometry.attributes.position) return;
    parts.push(o);
    if (o.isSkinnedMesh) o.skeleton.update();
    vertices += o.geometry.attributes.position.count * (o.isInstancedMesh ? o.count : 1);
    for (const mat of [].concat(o.material)) if (mat?.name) materialNames.add(mat.name);
  });
  if (!vertices) throw Error('Model has no visible mesh vertices');
  // Measure the surface itself, including instancing and the chosen animation pose.
  const point = new V(), matrix = new T.Matrix4(), instance = new T.Matrix4();
  function walk(fn) {
    for (const o of parts) {
      const n = o.isInstancedMesh ? o.count : 1;
      for (let i=0;i<n;i++) {
        if (o.isInstancedMesh) {
          o.getMatrixAt(i,instance);
          matrix.multiplyMatrices(o.matrixWorld,instance);
        } else matrix.copy(o.matrixWorld);
        for (let j=0;j<o.geometry.attributes.position.count;j++) {
          o.getVertexPosition(j,point);
          fn(point.applyMatrix4(matrix));
        }
      }
    }
  }
  const box = new T.Box3();
  walk(p => box.expandByPoint(p));
  const center = box.getCenter(new V());
  if (!(box.getSize(new V()).length()>0) || !Number.isFinite(center.y))
    throw Error('Invalid or empty bounds');
  root.position.set(-center.x,-box.min.y,-center.z);
  m.freeHeight = true;
  root.updateMatrixWorld(true);
  v.setPartVisible(m.inner,true); // Refresh the viewer's shadow frame after the pose change.
  center.add(root.position);
  const target = center.clone().add(new V(...s.offset));
  const a = rad(s.azimuth), e = rad(s.elevation);
  const z = new V(Math.sin(a)*Math.cos(e),Math.sin(e),Math.cos(a)*Math.cos(e));
  const x = new V(Math.cos(a),0,-Math.sin(a)), y = new V().crossVectors(z,x);
  const tan = Math.tan(rad(s.fov)/2), aspect = v.camera.aspect;
  let dist = 0;
  walk(p => {
    p.sub(target);
    dist = Math.max(dist,p.dot(z) + Math.max(Math.abs(p.dot(x))/aspect,Math.abs(p.dot(y)))/(s.fill*tan));
  });
  dist = s.distance ?? dist;
  if (!(dist > 0)) throw Error('Invalid camera distance');
  const pose = {name:'Product', position:target.clone().addScaledVector(z,dist).toArray(),
      target:target.toArray(),fov:s.fov,near:Math.min(.005,dist/100),far:Math.max(100,dist*10)};
  v.applyCamera(pose);
  v.camera.updateMatrixWorld(true);
  const projected = new T.Box3();
  walk(p => projected.expandByPoint(p.project(v.camera)));
  const clipped = [...projected.min.toArray(),...projected.max.toArray()].some(n=>!Number.isFinite(n)||Math.abs(n)>1.0001);
  if (clipped && s.distance === null) throw Error('Automatic camera clipped the subject');
  const sun = v.scene.children.find(c=>c.isDirectionalLight);
  sun.intensity *= s.key;
  v.scene.environmentIntensity = s.environment;
  for (const desc of s.lights) {
    const {light,proxy} = v.addLight(desc.type);
    light.position.copy(center).add(new V(...desc.position));
    light.lookAt(center);
    light.color.set(desc.color);
    light.intensity = desc.intensity;
    if (desc.type==='area') [light.width,light.height] = desc.size;
    proxy.visible = false;
    light.updateMatrixWorld(true);
  }
  v.deselect();
  if (s.glass==='strict') {
    if (!m.glass.length) throw Error('No eligible KeyShot volume glass in this GLB');
    v.toggleGlassReading();
    if (v.glassReading.openPBR) throw Error('Glass mode did not change');
  }
  for (let i=0;i<({aces:0,agx:2,neutral:3})[s.tone];i++) key('t');
  v.renderer.toneMappingExposure = s.exposure;
  v.setBackgroundColor(s.background,{save:false,quiet:true});
  Object.assign(v.ground,{enabled:s.ground!=='off',litFloor:s.ground==='lit',only:s.ground==='only',
    reflections:s.reflection>0,strength:s.reflection,roughness:s.roughness,
    reflectEnvironment:s.reflectHDR,cast:s.shadow,occlusion:s.ao});
  v.applyGround();
  v.hdri.rotation = s.hdriRotation;
  v.applyHDRI(s.showHDR);
  await next(); await next();
  if (s.samples) {
    await v.togglePathTracing();
    if (!v.pt.enabled || !v.pt.tracer) throw Error('Path tracing unavailable');
    // Eliminate the viewer transition from raster to the sampled buffer.
    v.pt.tracer.fadeDuration = 0;
  }
  return {meshes:parts.length, vertices, materials:[...materialNames].slice(0,100),
    glassMaterials:m.glass.length, rootPosition:root.position.toArray(),
    rootQuaternion:root.quaternion.toArray(), importYaw:v.CONFIG.modelYaw*180/Math.PI,
    projectedBounds:[projected.min.toArray(),projected.max.toArray()],clipped,
    hdrPixels:[v.env.equirect.image.width,v.env.equirect.image.height],
    engine:'Export Viewer',threeRevision:T.REVISION};
}
