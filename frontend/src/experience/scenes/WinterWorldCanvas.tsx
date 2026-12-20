import { useEffect, useMemo, useRef, useState } from "react";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import * as THREE from "three";

interface WinterWorldProps {
  progress: number;
  onWebGLError: () => void;
}

const ROAD_POINTS = [
  new THREE.Vector3(-12, 0.15, 5),
  new THREE.Vector3(-6, 0.15, 2.2),
  new THREE.Vector3(0, 0.15, 0.4),
  new THREE.Vector3(6, 0.15, -1.6),
  new THREE.Vector3(11.5, 0.15, -3.5),
];

const CAMERA_POSITIONS = [
  new THREE.Vector3(-18, 9.5, 19),   // Scene 1: Wide alpine valley
  new THREE.Vector3(-9, 6.2, 13.5),  // Scene 2: Isolated shelters
  new THREE.Vector3(-13, 4.2, 9.5),  // Scene 3: Collection centre
  new THREE.Vector3(-3, 4.5, 10.5),  // Scene 4: Valley journey
  new THREE.Vector3(3.5, 5.2, 8.8),  // Scene 5: Unexpected change
  new THREE.Vector3(2.5, 12.5, 12),  // Scene 6: Intelligence network view
  new THREE.Vector3(10.5, 4.4, 5.8), // Scene 7: Warmth delivered
  new THREE.Vector3(0, 9.0, 17.5),   // Scene 8: Mission Control overview
];

const CAMERA_TARGETS = [
  new THREE.Vector3(0, 1.5, 0),
  new THREE.Vector3(4, 1.2, -1),
  new THREE.Vector3(-11.5, 1.2, 4.5),
  new THREE.Vector3(0, 0.8, 0.4),
  new THREE.Vector3(6.5, 1.2, -1.6),
  new THREE.Vector3(2.5, 1.4, -1),
  new THREE.Vector3(10.5, 1.2, -3.2),
  new THREE.Vector3(0, 1.2, 0),
];

function CameraRig({ progress }: { progress: number }) {
  const { camera } = useThree();
  const posCurve = useMemo(() => new THREE.CatmullRomCurve3(CAMERA_POSITIONS), []);
  const targetCurve = useMemo(() => new THREE.CatmullRomCurve3(CAMERA_TARGETS), []);
  const desiredPos = useMemo(() => new THREE.Vector3(), []);
  const desiredTarget = useMemo(() => new THREE.Vector3(), []);
  const currentTarget = useMemo(() => new THREE.Vector3(0, 1.5, 0), []);

  useFrame((_, delta) => {
    const t = THREE.MathUtils.clamp(progress, 0, 1);
    posCurve.getPointAt(t, desiredPos);
    targetCurve.getPointAt(t, desiredTarget);
    const lerpAlpha = 1 - Math.exp(-delta * 4.5);
    camera.position.lerp(desiredPos, lerpAlpha);
    currentTarget.lerp(desiredTarget, lerpAlpha);
    camera.lookAt(currentTarget);
  });

  return null;
}

function InstancedPineForest({ count }: { count: number }) {
  const trunkRef = useRef<THREE.InstancedMesh>(null);
  const foliageRef = useRef<THREE.InstancedMesh>(null);

  const transforms = useMemo(() => {
    const items: Array<{ x: number; z: number; scale: number }> = [];
    for (let i = 0; i < count; i++) {
      const angle = (i / count) * Math.PI * 2 + (i % 5) * 0.37;
      const radius = 6.5 + ((i * 7.31) % 13.5);
      const x = Math.cos(angle) * radius;
      const z = Math.sin(angle) * radius * 0.65 - 2;
      // Keep clear of the valley road corridor
      if (Math.abs(z + x * 0.32 - 0.8) < 2.4) continue;
      items.push({ x, z, scale: 0.75 + ((i * 19) % 10) * 0.065 });
    }
    return items;
  }, [count]);

  const trunkGeo = useMemo(() => new THREE.CylinderGeometry(0.11, 0.15, 0.6, 6), []);
  const foliageGeo = useMemo(() => new THREE.ConeGeometry(0.68, 1.9, 6), []);
  const trunkMat = useMemo(() => new THREE.MeshStandardMaterial({ color: "#2d2622", roughness: 0.9 }), []);
  const foliageMat = useMemo(() => new THREE.MeshStandardMaterial({ color: "#1d4354", roughness: 0.82 }), []);

  useEffect(() => {
    const dummy = new THREE.Object3D();
    transforms.forEach((item, idx) => {
      dummy.position.set(item.x, 0.3 * item.scale, item.z);
      dummy.scale.setScalar(item.scale);
      dummy.updateMatrix();
      trunkRef.current?.setMatrixAt(idx, dummy.matrix);

      dummy.position.set(item.x, 1.35 * item.scale, item.z);
      dummy.updateMatrix();
      foliageRef.current?.setMatrixAt(idx, dummy.matrix);
    });
    if (trunkRef.current) trunkRef.current.instanceMatrix.needsUpdate = true;
    if (foliageRef.current) foliageRef.current.instanceMatrix.needsUpdate = true;

    return () => {
      trunkGeo.dispose();
      foliageGeo.dispose();
      trunkMat.dispose();
      foliageMat.dispose();
    };
  }, [transforms, trunkGeo, foliageGeo, trunkMat, foliageMat]);

  return (
    <group>
      <instancedMesh ref={trunkRef} args={[trunkGeo, trunkMat, transforms.length]} />
      <instancedMesh ref={foliageRef} args={[foliageGeo, foliageMat, transforms.length]} />
    </group>
  );
}

function SnowParticles({ count }: { count: number }) {
  const meshRef = useRef<THREE.InstancedMesh>(null);
  const geo = useMemo(() => new THREE.OctahedronGeometry(0.065, 0), []);
  const mat = useMemo(
    () => new THREE.MeshBasicMaterial({ color: "#f1f5f9", transparent: true, opacity: 0.7 }),
    [],
  );

  const seeds = useMemo(
    () =>
      Array.from({ length: count }, (_, idx) => ({
        x: ((idx * 37.7) % 38) - 19,
        y: ((idx * 17.3) % 14) + 0.5,
        z: ((idx * 29.1) % 26) - 13,
        speed: 0.7 + ((idx * 13) % 10) * 0.08,
        drift: ((idx % 7) - 3) * 0.08,
      })),
    [count],
  );

  const dummy = useMemo(() => new THREE.Object3D(), []);

  useEffect(() => {
    return () => {
      geo.dispose();
      mat.dispose();
    };
  }, [geo, mat]);

  useFrame((state) => {
    const mesh = meshRef.current;
    if (!mesh) return;
    const elapsed = state.clock.getElapsedTime();
    for (let i = 0; i < seeds.length; i++) {
      const s = seeds[i];
      const y = ((s.y - elapsed * s.speed) % 14 + 14) % 14 + 0.4;
      const x = s.x + Math.sin(elapsed * 0.6 + i) * s.drift;
      dummy.position.set(x, y, s.z);
      dummy.updateMatrix();
      mesh.setMatrixAt(i, dummy.matrix);
    }
    mesh.instanceMatrix.needsUpdate = true;
  });

  return <instancedMesh ref={meshRef} args={[geo, mat, count]} />;
}

function WinterDiorama({ progress }: { progress: number }) {
  const roadCurve = useMemo(() => new THREE.CatmullRomCurve3(ROAD_POINTS), []);
  const roadGeo = useMemo(() => new THREE.TubeGeometry(roadCurve, 48, 0.35, 8, false), [roadCurve]);
  const roadMat = useMemo(
    () => new THREE.MeshStandardMaterial({ color: "#1b334c", roughness: 0.9 }),
    [],
  );

  const splitBranchCurveA = useMemo(
    () =>
      new THREE.CatmullRomCurve3([
        new THREE.Vector3(0.5, 1.4, 0.4),
        new THREE.Vector3(4.2, 3.0, -0.5),
        new THREE.Vector3(8.5, 1.6, -2.2),
      ]),
    [],
  );
  const splitBranchCurveB = useMemo(
    () =>
      new THREE.CatmullRomCurve3([
        new THREE.Vector3(0.5, 1.4, 0.4),
        new THREE.Vector3(6.2, 3.4, -3.8),
        new THREE.Vector3(12.2, 1.6, -5.2),
      ]),
    [],
  );

  const branchGeoA = useMemo(() => new THREE.TubeGeometry(splitBranchCurveA, 28, 0.08, 6, false), [splitBranchCurveA]);
  const branchGeoB = useMemo(() => new THREE.TubeGeometry(splitBranchCurveB, 28, 0.08, 6, false), [splitBranchCurveB]);

  useEffect(() => {
    return () => {
      roadGeo.dispose();
      roadMat.dispose();
      branchGeoA.dispose();
      branchGeoB.dispose();
    };
  }, [roadGeo, roadMat, branchGeoA, branchGeoB]);

  const vanRef = useRef<THREE.Group>(null);
  const vanPos = useMemo(() => new THREE.Vector3(), []);
  const vanLook = useMemo(() => new THREE.Vector3(), []);

  useFrame(() => {
    if (!vanRef.current) return;
    const roadT = THREE.MathUtils.clamp((progress - 0.22) / 0.56, 0.03, 0.96);
    roadCurve.getPointAt(roadT, vanPos);
    roadCurve.getPointAt(Math.min(0.99, roadT + 0.02), vanLook);
    vanRef.current.position.set(vanPos.x, vanPos.y + 0.48, vanPos.z);
    vanRef.current.lookAt(vanLook.x, vanLook.y + 0.48, vanLook.z);
  });

  const warmth = THREE.MathUtils.clamp((progress - 0.62) / 0.25, 0, 1);
  const showNetwork = progress >= 0.54 && progress <= 0.94;
  const shelterWindowColor = warmth > 0.35 ? "#ffad55" : "#69ddf5";
  const isCompactDevice = typeof window !== "undefined" && window.innerWidth < 768;

  return (
    <>
      <color attach="background" args={["#07111f"]} />
      <fog attach="fog" args={["#0b1b2e", 14, 48]} />

      <ambientLight intensity={0.55} color="#a9cbe8" />
      <directionalLight position={[10, 18, 12]} intensity={1.15} color="#d9ecff" />
      <pointLight position={[-11.5, 3, 5]} intensity={3.5} distance={10} color="#ffad55" />
      <pointLight
        position={[10, 3.5, -3.5]}
        intensity={1.2 + warmth * 6}
        distance={14}
        color={warmth > 0.4 ? "#ffad55" : "#69ddf5"}
      />

      {/* Snow ground valley */}
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0, 0]}>
        <planeGeometry args={[80, 60]} />
        <meshStandardMaterial color="#b9cde0" roughness={0.92} metalness={0.04} />
      </mesh>

      {/* Sculptural low-poly alpine mountain range */}
      {[
        { pos: [-16, 4.8, -14] as [number, number, number], r: 7.5, h: 10 },
        { pos: [-4, 6.2, -16] as [number, number, number], r: 9.2, h: 13 },
        { pos: [10, 5.4, -15] as [number, number, number], r: 8.2, h: 11.2 },
        { pos: [21, 4.2, -12] as [number, number, number], r: 6.5, h: 8.8 },
      ].map((m, idx) => (
        <group key={idx} position={m.pos}>
          <mesh>
            <coneGeometry args={[m.r, m.h, 6]} />
            <meshStandardMaterial color="#142c46" roughness={0.88} flatShading />
          </mesh>
          <mesh position={[0, m.h * 0.28, 0]}>
            <coneGeometry args={[m.r * 0.44, m.h * 0.44, 6]} />
            <meshStandardMaterial color="#e6f0fa" roughness={0.85} flatShading />
          </mesh>
        </group>
      ))}

      {/* Winding road */}
      <mesh geometry={roadGeo} material={roadMat} />

      {/* Collection Centre Depot (left) */}
      <group position={[-12, 0, 5]}>
        <mesh position={[0, 0.85, 0]}>
          <boxGeometry args={[2.6, 1.7, 2]} />
          <meshStandardMaterial color="#17334f" roughness={0.8} />
        </mesh>
        <mesh position={[0, 2.05, 0]} rotation={[0, Math.PI / 4, 0]}>
          <coneGeometry args={[2.1, 1.0, 4]} />
          <meshStandardMaterial color="#e6f0fa" roughness={0.85} />
        </mesh>
        <mesh position={[0.6, 0.9, 1.02]}>
          <planeGeometry args={[0.7, 0.6]} />
          <meshBasicMaterial color="#ffad55" />
        </mesh>
        {/* Traceable Blanket & Jacket Bundles */}
        <mesh position={[1.8, 0.35, 0.4]}>
          <boxGeometry args={[0.6, 0.6, 0.6]} />
          <meshStandardMaterial color="#ffad55" roughness={0.6} />
        </mesh>
        <mesh position={[2.45, 0.28, 0.1]}>
          <boxGeometry args={[0.5, 0.5, 0.5]} />
          <meshStandardMaterial color="#69ddf5" roughness={0.6} />
        </mesh>
      </group>

      {/* Relief Vehicle */}
      <group ref={vanRef}>
        <mesh position={[0, 0.1, 0]}>
          <boxGeometry args={[0.85, 0.65, 1.6]} />
          <meshStandardMaterial color="#ffad55" roughness={0.45} />
        </mesh>
        <mesh position={[0, 0.25, 0.55]}>
          <boxGeometry args={[0.72, 0.34, 0.48]} />
          <meshStandardMaterial color="#0b192c" roughness={0.3} />
        </mesh>
      </group>

      {/* Shelter A & Shelter B */}
      {[
        { pos: [8.5, 0, -2.2] as [number, number, number], glow: shelterWindowColor },
        { pos: [12.2, 0, -5.2] as [number, number, number], glow: warmth > 0.55 ? "#ffad55" : "#69ddf5" },
      ].map((shelter, idx) => (
        <group key={idx} position={shelter.pos}>
          <mesh position={[0, 0.75, 0]}>
            <boxGeometry args={[1.9, 1.5, 1.6]} />
            <meshStandardMaterial color="#142c46" roughness={0.85} />
          </mesh>
          <mesh position={[0, 1.85, 0]} rotation={[0, Math.PI / 4, 0]}>
            <coneGeometry args={[1.6, 0.9, 4]} />
            <meshStandardMaterial color="#f1f5f9" roughness={0.85} />
          </mesh>
          <mesh position={[0, 0.85, 0.82]}>
            <planeGeometry args={[0.55, 0.5]} />
            <meshBasicMaterial color={shelter.glow} />
          </mesh>
        </group>
      ))}

      {/* Scene 6 Luminous Route Network Transformation */}
      {showNetwork && (
        <group>
          <mesh geometry={branchGeoA}>
            <meshBasicMaterial color="#69ddf5" />
          </mesh>
          <mesh geometry={branchGeoB}>
            <meshBasicMaterial color="#ffad55" />
          </mesh>
          <mesh position={[0.5, 1.4, 0.4]}>
            <sphereGeometry args={[0.32, 16, 16]} />
            <meshBasicMaterial color="#ffad55" />
          </mesh>
          <mesh position={[8.5, 1.6, -2.2]}>
            <sphereGeometry args={[0.28, 16, 16]} />
            <meshBasicMaterial color="#69ddf5" />
          </mesh>
          <mesh position={[12.2, 1.6, -5.2]}>
            <sphereGeometry args={[0.28, 16, 16]} />
            <meshBasicMaterial color="#ffad55" />
          </mesh>
        </group>
      )}

      <InstancedPineForest count={isCompactDevice ? 28 : 54} />
      <SnowParticles count={isCompactDevice ? 70 : 160} />
      <CameraRig progress={progress} />
    </>
  );
}

export function WinterWorldCanvas({ progress, onWebGLError }: WinterWorldProps) {
  const [hidden, setHidden] = useState(
    typeof document !== "undefined" ? document.hidden : false,
  );

  useEffect(() => {
    const onVisibility = () => setHidden(document.hidden);
    document.addEventListener("visibilitychange", onVisibility);
    return () => document.removeEventListener("visibilitychange", onVisibility);
  }, []);

  const isCompact = typeof window !== "undefined" && window.innerWidth < 768;

  return (
    <Canvas
      dpr={isCompact ? [1, 1.25] : [1, 1.5]}
      frameloop={hidden ? "never" : "always"}
      camera={{ position: [-18, 9.5, 19], fov: 42, near: 0.1, far: 120 }}
      gl={{ antialias: true, powerPreference: "high-performance" }}
      onCreated={({ gl }) => {
        const canvas = gl.domElement;
        const onLost = (e: Event) => {
          e.preventDefault();
          onWebGLError();
        };
        canvas.addEventListener("webglcontextlost", onLost, false);
      }}
    >
      <WinterDiorama progress={progress} />
    </Canvas>
  );
}
