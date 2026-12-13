/**
 :: Time Planning Bureau - pure 3D multi-cosmic interface
 * Bureau of Time - Pure 3D Multiverse View
 *
 :: Spaceship perspective: flying along time lines, cards are like billboards to observers
 * WASD Mobile, mouse controls the perspective
 */

"use client";

import React, { useEffect, useState, useMemo, useRef, Suspense } from "react";
import { createPortal } from "react-dom";
import { useTranslations } from "next-intl";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { Float, Stars, Text, RoundedBox } from "@react-three/drei";
import * as THREE from "three";
import apiClient, { EndState } from "@/lib/api";

// Interface definition
interface VersionInfo {
  id: string;
  version_number: number;
  label?: string;
  source: string;
  created_at: string;
  parent_version_id?: string;
  tree_id: string;
  tree_number: number;
  has_children: boolean;
}

interface TreeNode {
  version: VersionInfo;
  children: TreeNode[];
  x: number;
  y: number;
  z: number;
  depth: number;
}

interface VersionEndStates {
  active: EndState[];
  excluded: EndState[];
}

interface MultiverseView3DProps {
  versions: VersionInfo[];
  projectId: string;
  onClose: () => void;
  currentVersionId?: string;
  onSwitchTo2D?: () => void;
}

// Initial Camera Settings
const INITIAL_CAMERA = {
  position: new THREE.Vector3(0, 12, 25),
  rotation: new THREE.Euler(-0.4, 0, 0, "YXZ"), // Overlooking angle.
};

// Speed Tray
const SPEED_LEVELS = [
  { label: "Slow", value: 0.08 },
  { label: "Medium", value: 0.18 },
  { label: "Come on.", value: 0.35 },
];

// Spacecraft camera control - WASD Mobile + Mouse perspective
function SpaceshipControls({
  onResetCamera,
  speedLevel = 0,
  invertVertical = false,
  invertHorizontal = false,
}: {
  onResetCamera?: (resetFn: () => void) => void;
  speedLevel?: number;
  invertVertical?: boolean;
  invertHorizontal?: boolean;
}) {
  const { camera, gl } = useThree();
  const keysPressed = useRef<Set<string>>(new Set());
  const mouseDown = useRef(false);
  const euler = useRef(new THREE.Euler(0, 0, 0, "YXZ"));
  const velocity = useRef(new THREE.Vector3());

  // Use ref to store invert settings so that the event listener can access the latest value
  const invertVerticalRef = useRef(invertVertical);
  const invertHorizontalRef = useRef(invertHorizontal);
  invertVerticalRef.current = invertVertical;
  invertHorizontalRef.current = invertHorizontal;

  const MOVE_SPEED = SPEED_LEVELS[speedLevel]?.value ?? 0.08;
  const MOUSE_SENSITIVITY = 0.002;
  const DAMPING = 0.9;

  // Reset camera to initial position
  const resetCamera = () => {
    camera.position.copy(INITIAL_CAMERA.position);
    euler.current.copy(INITIAL_CAMERA.rotation);
    camera.quaternion.setFromEuler(euler.current);
    velocity.current.set(0, 0, 0);
  };

  // Exposure Reset Function
  useEffect(() => {
    if (onResetCamera) {
      onResetCamera(resetCamera);
    }
  }, [onResetCamera]);

  // Initialize camera position and direction
  useEffect(() => {
    camera.position.copy(INITIAL_CAMERA.position);
    euler.current.copy(INITIAL_CAMERA.rotation);
    camera.quaternion.setFromEuler(euler.current);
  }, [camera]);

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      keysPressed.current.add(e.key.toLowerCase());
    };
    const handleKeyUp = (e: KeyboardEvent) => {
      keysPressed.current.delete(e.key.toLowerCase());
    };
    const handleMouseDown = (e: MouseEvent) => {
      if (e.button === 0 || e.button === 2) {
        mouseDown.current = true;
      }
    };
    const handleMouseUp = () => {
      mouseDown.current = false;
    };
    const handleMouseMove = (e: MouseEvent) => {
      if (!mouseDown.current) return;

      const hMult = invertHorizontalRef.current ? -1 : 1;
      const vMult = invertVerticalRef.current ? -1 : 1;

      euler.current.setFromQuaternion(camera.quaternion);
      euler.current.y += e.movementX * MOUSE_SENSITIVITY * hMult;
      euler.current.x += e.movementY * MOUSE_SENSITIVITY * vMult;
      euler.current.x = Math.max(-Math.PI / 2, Math.min(Math.PI / 2, euler.current.x));
      camera.quaternion.setFromEuler(euler.current);
    };
    const handleContextMenu = (e: Event) => {
      e.preventDefault();
    };

    const canvas = gl.domElement;
    window.addEventListener("keydown", handleKeyDown);
    window.addEventListener("keyup", handleKeyUp);
    canvas.addEventListener("mousedown", handleMouseDown);
    window.addEventListener("mouseup", handleMouseUp);
    window.addEventListener("mousemove", handleMouseMove);
    canvas.addEventListener("contextmenu", handleContextMenu);

    return () => {
      window.removeEventListener("keydown", handleKeyDown);
      window.removeEventListener("keyup", handleKeyUp);
      canvas.removeEventListener("mousedown", handleMouseDown);
      window.removeEventListener("mouseup", handleMouseUp);
      window.removeEventListener("mousemove", handleMouseMove);
      canvas.removeEventListener("contextmenu", handleContextMenu);
    };
  }, [camera, gl]);

  useFrame(() => {
    const direction = new THREE.Vector3();
    const right = new THREE.Vector3();
    const up = new THREE.Vector3(0, 1, 0);

    // Get the camera in the direction.
    camera.getWorldDirection(direction);
    right.crossVectors(direction, up).normalize();

    // Calculate acceleration
    const accel = new THREE.Vector3();

    if (keysPressed.current.has("w") || keysPressed.current.has("arrowup")) {
      accel.add(direction);
    }
    if (keysPressed.current.has("s") || keysPressed.current.has("arrowdown")) {
      accel.sub(direction);
    }
    if (keysPressed.current.has("a") || keysPressed.current.has("arrowleft")) {
      accel.sub(right);
    }
    if (keysPressed.current.has("d") || keysPressed.current.has("arrowright")) {
      accel.add(right);
    }
    if (keysPressed.current.has(" ")) {
      accel.add(up);
    }
    if (keysPressed.current.has("shift")) {
      accel.sub(up);
    }

    // Apply acceleration
    if (accel.length() > 0) {
      accel.normalize().multiplyScalar(MOVE_SPEED);
      velocity.current.add(accel);
    }

    // Apply block and position updates
    velocity.current.multiplyScalar(DAMPING);
    camera.position.add(velocity.current);
  });

  return null;
}

// 3D final card component - with light effect
function EndStateCard3D({
  endState,
  position,
  index = 0,
}: {
  endState: EndState;
  position: [number, number, number];
  index?: number;
}) {
  const groupRef = useRef<THREE.Group>(null);
  const glowRef = useRef<THREE.Mesh>(null);
  const [hovered, setHovered] = useState(false);

  const probPercent = Math.round(endState.probability * 100);
  const displayName =
    endState.label.length > 12
      ? endState.label.slice(0, 12) + "..."
      : endState.label;

  // It's a probability-based luminous strength.
  const glowIntensity = 0.2 + endState.probability * 0.4;

  useFrame((state) => {
    const time = state.clock.elapsedTime;

    if (groupRef.current) {
      const targetScale = hovered ? 1.1 : 1;
      groupRef.current.scale.lerp(
        new THREE.Vector3(targetScale, targetScale, targetScale),
        0.1
      );
    }

    // Border breathing effect
    if (glowRef.current) {
      const material = glowRef.current.material as THREE.MeshBasicMaterial;
      const baseOpacity = hovered ? 0.5 : 0.2;
      const pulse = Math.sin(time * 2.5 + index * 0.5) * 0.1;
      material.opacity = baseOpacity + pulse;
    }
  });

  return (
    <group ref={groupRef} position={position}>
      {/* Outer luminous. */}
      <mesh position={[0, 0, -0.02]}>
        <planeGeometry args={[2.3, 0.9]} />
        <meshBasicMaterial
          color="#8b5cf6"
          transparent
          opacity={glowIntensity * 0.15}
          blending={THREE.AdditiveBlending}
        />
      </mesh>

      {/* Card Background - Fixed in the positive direction of Z */}
      <mesh
        onPointerOver={() => setHovered(true)}
        onPointerOut={() => setHovered(false)}
      >
        <RoundedBox args={[2, 0.7, 0.03]} radius={0.05} smoothness={4}>
          <meshPhysicalMaterial
            color="#0f0a1f"
            transparent
            opacity={0.92}
            roughness={0.05}
            metalness={0.2}
            clearcoat={1}
          />
        </RoundedBox>
      </mesh>

      {/* Lighted frame - breathing effect */}
      <mesh ref={glowRef}>
        <RoundedBox args={[2.04, 0.74, 0.04]} radius={0.05} smoothness={4}>
          <meshBasicMaterial
            color="#a78bfa"
            transparent
            opacity={0.25}
            wireframe
          />
        </RoundedBox>
      </mesh>

      {/* Probability - Brighter */}
      <Text
        position={[-0.75, 0.05, 0.02]}
        fontSize={0.24}
        color="#e0e7ff"
        anchorX="left"
        anchorY="middle"
      >
        {probPercent}%
      </Text>

      {/* Name */}
      <Text
        position={[0.15, 0.05, 0.02]}
        fontSize={0.14}
        color="#c4b5fd"
        anchorX="left"
        anchorY="middle"
      >
        {displayName}
      </Text>

      {/* Bottom Probability Bar - enhanced light */}
      <mesh position={[-1 + endState.probability, -0.26, 0.02]}>
        <boxGeometry args={[endState.probability * 1.8, 0.05, 0.01]} />
        <meshBasicMaterial
          color="#a78bfa"
          transparent
          opacity={0.9}
        />
      </mesh>

      {/* Probability strips of light. */}
      <mesh position={[-1 + endState.probability, -0.26, 0.01]}>
        <boxGeometry args={[endState.probability * 1.9, 0.12, 0.01]} />
        <meshBasicMaterial
          color="#8b5cf6"
          transparent
          opacity={0.3}
          blending={THREE.AdditiveBlending}
        />
      </mesh>

      {/* Permanent Soft and Light Source */}
      <pointLight
        color="#8b5cf6"
        intensity={glowIntensity * 0.5}
        distance={2}
      />

      {hovered && <pointLight color="#c4b5fd" intensity={1} distance={4} />}
    </group>
  );
}

// 3D version node - Fixed direction, breathing light
function VersionNode3D({
  node,
  endStates,
  isCurrentVersion,
}: {
  node: TreeNode;
  endStates: VersionEndStates;
  isCurrentVersion: boolean;
}) {
  const groupRef = useRef<THREE.Group>(null);
  const [hovered, setHovered] = useState(false);

  const versionName = node.version.label || `v${node.version.version_number}`;
  const glowColor = isCurrentVersion ? "#a78bfa" : "#818cf8";

  useFrame(() => {
    if (groupRef.current) {
      const targetScale = hovered ? 1.08 : 1;
      groupRef.current.scale.lerp(
        new THREE.Vector3(targetScale, targetScale, targetScale),
        0.1
      );
    }
  });

  return (
    <Float
      speed={1}
      rotationIntensity={0}
      floatIntensity={0.15}
      floatingRange={[-0.03, 0.03]}
    >
      <group ref={groupRef} position={[node.x, node.y, node.z]}>
        {/* Main Panel - Fixed to Positive Z */}
        <mesh
          onPointerOver={() => setHovered(true)}
          onPointerOut={() => setHovered(false)}
        >
          <RoundedBox args={[2.5, 1.4, 0.06]} radius={0.12} smoothness={4}>
            <meshPhysicalMaterial
              color="#0a0815"
              transparent
              opacity={0.92}
              roughness={0.05}
              metalness={0.3}
              clearcoat={1}
              clearcoatRoughness={0.05}
            />
          </RoundedBox>
        </mesh>

        {/* Light Borders */}
        <mesh>
          <RoundedBox args={[2.56, 1.46, 0.08]} radius={0.12} smoothness={4}>
            <meshBasicMaterial
              color={glowColor}
              transparent
              opacity={hovered ? 0.5 : 0.2}
              wireframe
            />
          </RoundedBox>
        </mesh>

        {/* Version Name */}
        <Text
          position={[0, 0.35, 0.05]}
          fontSize={0.36}
          color="#e0e7ff"
          anchorX="center"
          anchorY="middle"
        >
          {versionName}
        </Text>

        {/* Final Number */}
        <Text
          position={[0, -0.05, 0.05]}
          fontSize={0.16}
          color="#a5b4fc"
          anchorX="center"
          anchorY="middle"
        >
          {endStates.active.length} outcomes
        </Text>

        {/* Current version tag - enhanced light */}
        {isCurrentVersion && (
          <group position={[1.05, 0.55, 0.05]}>
            <mesh>
              <sphereGeometry args={[0.12, 16, 16]} />
              <meshBasicMaterial
                color="#c4b5fd"
                transparent
                opacity={0.95}
              />
            </mesh>
            {/* Zero. */}
            <mesh>
              <sphereGeometry args={[0.2, 16, 16]} />
              <meshBasicMaterial
                color="#a78bfa"
                transparent
                opacity={0.3}
                blending={THREE.AdditiveBlending}
              />
            </mesh>
            <pointLight color="#a78bfa" intensity={1.5} distance={4} />
          </group>
        )}

        {/* Point of light in the corner. */}
        {[[-1.15, 0.6], [1.15, 0.6], [-1.15, -0.6], [1.15, -0.6]].map(([x, y], i) => (
          <mesh key={i} position={[x, y, 0.04]}>
            <circleGeometry args={[0.03, 16]} />
            <meshBasicMaterial
              color="#c4b5fd"
              transparent
              opacity={0.7}
            />
          </mesh>
        ))}

        {/* Node Light */}
        <pointLight
          position={[0, 0, 2]}
          color={glowColor}
          intensity={hovered ? 2 : 0.8}
          distance={10}
        />
      </group>

      {/* Final Card - Vertically Below Node */}
      {endStates.active.slice(0, 4).map((es, i) => (
        <EndStateCard3D
          key={es.id}
          endState={es}
          position={[node.x, node.y - 1.2 - i * 0.85, node.z]}
          index={i}
        />
      ))}

      {endStates.active.length > 4 && (
        <Text
          position={[node.x, node.y - 1.2 - 4 * 0.85, node.z]}
          fontSize={0.14}
          color="#6366f1"
          anchorX="center"
          anchorY="middle"
        >
          +{endStates.active.length - 4} more
        </Text>
      )}
    </Float>
  );
}

// Destiny - Follow the z axis, with a strong sense of movement
function FateLine3D({
  start,
  end,
}: {
  start: [number, number, number];
  end: [number, number, number];
}) {
  const energyParticlesRef = useRef<THREE.Points>(null);
  const pulseRef = useRef<THREE.Mesh>(null);
  const glowIntensity = useRef(0);

  const curve = useMemo(() => {
    const startVec = new THREE.Vector3(...start);
    const endVec = new THREE.Vector3(...end);
    const midPoint = new THREE.Vector3().lerpVectors(startVec, endVec, 0.5);

    // Curve Up
    const deltaX = Math.abs(end[0] - start[0]);
    midPoint.y += deltaX > 0.5 ? 1.5 : 0.5;

    return new THREE.QuadraticBezierCurve3(startVec, midPoint, endVec);
  }, [start, end]);

  // Energy particles - more particles, move faster.
  const PARTICLE_COUNT = 40;
  const energyPositions = useMemo(() => {
    return new Float32Array(PARTICLE_COUNT * 3);
  }, []);

  const energySizes = useMemo(() => {
    return new Float32Array(PARTICLE_COUNT).map(() => Math.random() * 0.15 + 0.05);
  }, []);

  useFrame((state) => {
    const time = state.clock.elapsedTime;

    // Update Energy Particle - Rapid Flow
    if (energyParticlesRef.current) {
      const positions = energyParticlesRef.current.geometry.attributes.position.array as Float32Array;

      for (let i = 0; i < PARTICLE_COUNT; i++) {
        // Each particle has a different speed and phase.
        const speed = 0.3 + (i % 5) * 0.08;
        const phase = (i / PARTICLE_COUNT);
        const t = (phase + time * speed) % 1;
        const point = curve.getPoint(t);

        // Add a slight spiral effect
        const spiral = Math.sin(t * Math.PI * 4 + time * 2) * 0.05;
        positions[i * 3] = point.x + Math.cos(time * 3 + i) * spiral;
        positions[i * 3 + 1] = point.y + Math.sin(time * 3 + i) * spiral;
        positions[i * 3 + 2] = point.z;
      }
      energyParticlesRef.current.geometry.attributes.position.needsUpdate = true;
    }

    // Pulse light
    glowIntensity.current = 0.4 + Math.sin(time * 2) * 0.2;

    // Move pulseballs
    if (pulseRef.current) {
      const pulseT = (time * 0.4) % 1;
      const pulsePoint = curve.getPoint(pulseT);
      pulseRef.current.position.set(pulsePoint.x, pulsePoint.y, pulsePoint.z);
      const scale = 0.15 + Math.sin(time * 8) * 0.05;
      pulseRef.current.scale.setScalar(scale);
    }
  });

  return (
    <group>
      {/* Core beam */}
      <mesh>
        <tubeGeometry args={[curve, 64, 0.025, 8, false]} />
        <meshBasicMaterial
          color="#c4b5fd"
          transparent
          opacity={0.95}
        />
      </mesh>

      {/* Inner luminous. */}
      <mesh>
        <tubeGeometry args={[curve, 48, 0.06, 8, false]} />
        <meshStandardMaterial
          color="#8b5cf6"
          emissive="#8b5cf6"
          emissiveIntensity={0.8}
          transparent
          opacity={0.5}
        />
      </mesh>

      {/* Outer luminous. */}
      <mesh>
        <tubeGeometry args={[curve, 32, 0.12, 8, false]} />
        <meshBasicMaterial
          color="#6366f1"
          transparent
          opacity={0.15}
        />
      </mesh>

      {/* The outermost diffuse light. */}
      <mesh>
        <tubeGeometry args={[curve, 24, 0.25, 8, false]} />
        <meshBasicMaterial
          color="#4f46e5"
          transparent
          opacity={0.05}
        />
      </mesh>

      {/* Flowing energy particles. */}
      <points ref={energyParticlesRef}>
        <bufferGeometry>
          <bufferAttribute
            attach="attributes-position"
            args={[energyPositions, 3]}
          />
          <bufferAttribute
            attach="attributes-size"
            args={[energySizes, 1]}
          />
        </bufferGeometry>
        <pointsMaterial
          color="#e0e7ff"
          size={0.12}
          transparent
          opacity={0.9}
          sizeAttenuation
          blending={THREE.AdditiveBlending}
        />
      </points>

      {/* Moved pulsating ball - blue */}
      <mesh ref={pulseRef}>
        <sphereGeometry args={[1, 16, 16]} />
        <meshBasicMaterial
          color="#38bdf8"
          transparent
          opacity={0.85}
          blending={THREE.AdditiveBlending}
        />
      </mesh>

      {/* Start Photoring */}
      <group position={start}>
        <mesh>
          <ringGeometry args={[0.08, 0.15, 32]} />
          <meshBasicMaterial
            color="#c4b5fd"
            transparent
            opacity={0.8}
            side={THREE.DoubleSide}
          />
        </mesh>
        <pointLight color="#a78bfa" intensity={0.5} distance={3} />
      </group>

      {/* Ending Halo */}
      <group position={end}>
        <mesh>
          <ringGeometry args={[0.08, 0.15, 32]} />
          <meshBasicMaterial
            color="#c4b5fd"
            transparent
            opacity={0.8}
            side={THREE.DoubleSide}
          />
        </mesh>
        <pointLight color="#a78bfa" intensity={0.5} distance={3} />
      </group>
    </group>
  );
}

// Grid ground - Rotate to XZ flat surface.
function GridFloor() {
  const grid = useMemo(() => {
    return new THREE.GridHelper(
      300,
      300,
      new THREE.Color("#1e1b4b"),
      new THREE.Color("#0f0a1a")
    );
  }, []);

  return <primitive object={grid} position={[0, -10, 0]} />;
}

// Main scene
function MultiverseScene({
  versions,
  projectId,
  currentVersionId,
  onResetCameraReady,
  speedLevel,
  invertVertical,
  invertHorizontal,
}: {
  versions: VersionInfo[];
  projectId: string;
  currentVersionId?: string;
  onResetCameraReady?: (resetFn: () => void) => void;
  speedLevel: number;
  invertVertical: boolean;
  invertHorizontal: boolean;
}) {
  const [versionEndStates, setVersionEndStates] = useState<
    Map<string, VersionEndStates>
  >(new Map());
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    async function loadEndStates() {
      setLoading(true);
      const dataMap = new Map<string, VersionEndStates>();

      for (const version of versions) {
        try {
          const graphData = await apiClient.getGraph(projectId, version.id);
          const excludedNodeIds = new Set(
            graphData.nodes
              .filter(
                (n: any) =>
                  n.reality_status === "excluded" && n.node_type === "end_state"
              )
              .map((n: any) => n.id)
          );

          const endStates = graphData.end_states || [];
          const active = endStates.filter(
            (es: EndState) => !excludedNodeIds.has(es.id)
          );
          const excluded = endStates.filter((es: EndState) =>
            excludedNodeIds.has(es.id)
          );

          dataMap.set(version.id, { active, excluded });
        } catch (err) {
          console.error(
            `Failed to load end states for version ${version.id}:`,
            err
          );
          dataMap.set(version.id, { active: [], excluded: [] });
        }
      }

      setVersionEndStates(dataMap);
      setLoading(false);
    }

    if (versions.length > 0) {
      loadEndStates();
    } else {
      setLoading(false);
    }
  }, [versions, projectId]);

  // Build a 3D version of the tree - arranged along Z axis (tunnel layout)
  const { nodes, edges } = useMemo(() => {
    if (versions.length === 0) {
      return { nodes: [], edges: [] };
    }

    const versionMap = new Map<string, VersionInfo>();
    versions.forEach((v) => versionMap.set(v.id, v));

    const roots: VersionInfo[] = [];
    const childrenMap = new Map<string, VersionInfo[]>();

    versions.forEach((v) => {
      if (!v.parent_version_id || !versionMap.has(v.parent_version_id)) {
        roots.push(v);
      } else {
        const siblings = childrenMap.get(v.parent_version_id) || [];
        siblings.push(v);
        childrenMap.set(v.parent_version_id, siblings);
      }
    });

    // Arrange along Z-axis - Depth Direction
    const DEPTH_SPACING = 15; // z axis spacing
    const BRANCH_SPACING = 8; // x-axis branch spacing

    let currentX = 0;

    function buildNode(version: VersionInfo, depth: number): TreeNode {
      const children = (childrenMap.get(version.id) || [])
        .sort((a, b) => a.version_number - b.version_number)
        .map((child) => buildNode(child, depth + 1));

      return {
        version,
        children,
        x: 0,
        y: 0,
        z: -depth * DEPTH_SPACING, // Extend Far
        depth,
      };
    }

    function layoutNode(node: TreeNode): void {
      if (node.children.length === 0) {
        node.x = currentX;
        currentX += BRANCH_SPACING;
      } else {
        node.children.forEach(layoutNode);
        const firstChild = node.children[0];
        const lastChild = node.children[node.children.length - 1];
        node.x = (firstChild.x + lastChild.x) / 2;
      }
    }

    const allTrees: TreeNode[] = roots
      .sort(
        (a, b) =>
          a.tree_number - b.tree_number || a.version_number - b.version_number
      )
      .map((root) => buildNode(root, 0));

    allTrees.forEach(layoutNode);

    const allNodes: { node: TreeNode; index: number }[] = [];
    const allEdges: {
      start: [number, number, number];
      end: [number, number, number];
      id: string;
    }[] = [];
    let index = 0;

    function collectNodesAndEdges(node: TreeNode) {
      allNodes.push({ node, index });
      index++;

      node.children.forEach((child) => {
        allEdges.push({
          id: `${node.version.id}-${child.version.id}`,
          start: [node.x, node.y, node.z - 1],
          end: [child.x, child.y, child.z + 1],
        });
        collectNodesAndEdges(child);
      });
    }

    allTrees.forEach(collectNodesAndEdges);

    // Centered X-axis
    const centerX =
      allNodes.length > 0
        ? allNodes.reduce((sum, n) => sum + n.node.x, 0) / allNodes.length
        : 0;

    allNodes.forEach(({ node }) => {
      node.x -= centerX;
    });

    allEdges.forEach((edge) => {
      edge.start[0] -= centerX;
      edge.end[0] -= centerX;
    });

    return { nodes: allNodes, edges: allEdges };
  }, [versions]);

  if (loading || nodes.length === 0) {
    return (
      <>
        <ambientLight intensity={0.6} />
        <directionalLight position={[5, 5, 5]} intensity={1} />
        <pointLight position={[0, 0, 5]} intensity={1} color="#8b5cf6" />

        <Stars
          radius={100}
          depth={50}
          count={3000}
          factor={4}
          saturation={0}
          fade
          speed={0.5}
        />

        <GridFloor />

        <Float speed={2} rotationIntensity={0.3} floatIntensity={0.5}>
          <mesh>
            <torusGeometry args={[1, 0.1, 16, 100]} />
            <meshStandardMaterial
              color="#8b5cf6"
              emissive="#8b5cf6"
              emissiveIntensity={0.5}
            />
          </mesh>
        </Float>

        <SpaceshipControls onResetCamera={onResetCameraReady} speedLevel={speedLevel} invertVertical={invertVertical} invertHorizontal={invertHorizontal} />
      </>
    );
  }

  return (
    <>
      {/* Light */}
      <ambientLight intensity={0.5} />
      <directionalLight position={[10, 10, 10]} intensity={0.7} />
      <directionalLight position={[-10, -10, -10]} intensity={0.3} />

      {/* Star sky */}
      <Stars
        radius={250}
        depth={150}
        count={6000}
        factor={5}
        saturation={0.2}
        fade
        speed={0.3}
      />

      {/* Grid ground */}
      <GridFloor />

      {/* Fate Line */}
      {edges.map((edge) => (
        <FateLine3D key={edge.id} start={edge.start} end={edge.end} />
      ))}

      {/* Version Node */}
      {nodes.map(({ node }) => (
        <VersionNode3D
          key={node.version.id}
          node={node}
          endStates={
            versionEndStates.get(node.version.id) || {
              active: [],
              excluded: [],
            }
          }
          isCurrentVersion={node.version.id === currentVersionId}
        />
      ))}

      {/* Spacecraft control */}
      <SpaceshipControls onResetCamera={onResetCameraReady} speedLevel={speedLevel} invertVertical={invertVertical} invertHorizontal={invertHorizontal} />
    </>
  );
}

export default function MultiverseView3D({
  versions,
  projectId,
  onClose,
  currentVersionId,
  onSwitchTo2D,
}: MultiverseView3DProps) {
  const t = useTranslations("multiverse");
  const [mounted, setMounted] = useState(false);
  const [speedLevel, setSpeedLevel] = useState(0); // Default Slow Speed
  const [invertVertical, setInvertVertical] = useState(false);
  const [invertHorizontal, setInvertHorizontal] = useState(false);
  const resetCameraRef = useRef<(() => void) | null>(null);

  const handleResetCameraReady = (resetFn: () => void) => {
    resetCameraRef.current = resetFn;
  };

  const handleResetCamera = () => {
    if (resetCameraRef.current) {
      resetCameraRef.current();
    }
  };

  const cycleSpeed = () => {
    setSpeedLevel((prev) => (prev + 1) % SPEED_LEVELS.length);
  };

  useEffect(() => {
    setMounted(true);

    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);

    return () => {
      setMounted(false);
      window.removeEventListener("keydown", handleKeyDown);
    };
  }, [onClose]);

  if (!mounted) return null;

  const content = (
    <div
      style={{
        position: "fixed",
        top: 0,
        left: 0,
        right: 0,
        bottom: 0,
        width: "100vw",
        height: "100vh",
        zIndex: 99999,
        backgroundColor: "#030308",
        display: "flex",
        flexDirection: "column",
        overflow: "hidden",
      }}
    >
      {/* Top Bar */}
      <header
        className="absolute top-0 left-0 right-0 z-50 flex items-center justify-between px-8 py-6"
        style={{
          background:
            "linear-gradient(to bottom, rgba(3,3,8,0.9), transparent)",
        }}
      >
        <button
          onClick={onClose}
          className="flex items-center gap-2 text-white/50 hover:text-white/90 transition-colors group"
        >
          <svg
            className="w-5 h-5 group-hover:-translate-x-1 transition-transform"
            fill="none"
            viewBox="0 0 24 24"
            stroke="currentColor"
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth={2}
              d="M15 19l-7-7 7-7"
            />
          </svg>
          <span>{t("backToReality")}</span>
        </button>

        <div className="text-center">
          <h1 className="text-3xl font-bold tracking-[0.2em] gradient-text">
            {t("title")}
          </h1>
          <p className="text-[10px] tracking-[0.4em] text-slate-500 mt-1 uppercase">
            {t("subtitle")} • 3D
          </p>
        </div>

        <div className="flex items-center justify-end gap-3">
          {/* Speed Switch button */}
          <button
            onClick={cycleSpeed}
            className="flex items-center gap-2 px-3 py-1.5 rounded-lg bg-slate-800/50 text-slate-400 hover:text-white hover:bg-slate-700/50 transition-all text-xs"
            title="Toggle moving speed"
          >
            <svg
              className="w-4 h-4"
              fill="none"
              viewBox="0 0 24 24"
              stroke="currentColor"
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth={2}
                d="M13 10V3L4 14h7v7l9-11h-7z"
              />
            </svg>
            <span>{SPEED_LEVELS[speedLevel].label}</span>
          </button>

          {/* Up-down invert button */}
          <button
            onClick={() => setInvertVertical((v) => !v)}
            className={`flex items-center gap-2 px-3 py-1.5 rounded-lg transition-all text-xs ${
              invertVertical
                ? "bg-purple-600/50 text-purple-200"
                : "bg-slate-800/50 text-slate-400 hover:text-white hover:bg-slate-700/50"
            }`}
            title="Invert up and down."
          >
            <svg
              className="w-4 h-4"
              fill="none"
              viewBox="0 0 24 24"
              stroke="currentColor"
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth={2}
                d="M7 16V4m0 0L3 8m4-4l4 4m6 0v12m0 0l4-4m-4 4l-4-4"
              />
            </svg>
            <span>Inverting</span>
          </button>

          {/* Invert Left and Right button */}
          <button
            onClick={() => setInvertHorizontal((v) => !v)}
            className={`flex items-center gap-2 px-3 py-1.5 rounded-lg transition-all text-xs ${
              invertHorizontal
                ? "bg-purple-600/50 text-purple-200"
                : "bg-slate-800/50 text-slate-400 hover:text-white hover:bg-slate-700/50"
            }`}
            title="Invert left-and-right perspective operations"
          >
            <svg
              className="w-4 h-4"
              fill="none"
              viewBox="0 0 24 24"
              stroke="currentColor"
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth={2}
                d="M8 7h12m0 0l-4-4m4 4l-4 4m0 6H4m0 0l4 4m-4-4l4-4"
              />
            </svg>
            <span>Inverting</span>
          </button>

          {/* Reset View Button */}
          <button
            onClick={handleResetCamera}
            className="flex items-center gap-2 px-3 py-1.5 rounded-lg bg-slate-800/50 text-slate-400 hover:text-white hover:bg-slate-700/50 transition-all text-xs"
            title="Back to the initial perspective."
          >
            <svg
              className="w-4 h-4"
              fill="none"
              viewBox="0 0 24 24"
              stroke="currentColor"
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth={2}
                d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"
              />
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth={2}
                d="M3 3v5h5"
              />
            </svg>
            <span>Initial Perspective</span>
          </button>

          {onSwitchTo2D && (
            <div className="flex bg-slate-800/50 rounded-lg p-1">
              <button
                onClick={onSwitchTo2D}
                className="px-3 py-1 text-xs font-medium rounded text-slate-400 hover:text-white transition-all"
              >
                2D
              </button>
              <button className="px-3 py-1 text-xs font-medium rounded bg-purple-600 text-white shadow-lg shadow-purple-600/30">
                3D
              </button>
            </div>
          )}
          <span className="text-sm text-slate-400">
            {versions.length} {t("timelines")}
          </span>
        </div>
      </header>

      {/* 3D Canvas */}
      <div style={{ flex: 1, position: "relative" }}>
        <Canvas
          camera={{ position: [0, 2, 20], fov: 65 }}
          style={{
            position: "absolute",
            top: 0,
            left: 0,
            width: "100%",
            height: "100%",
          }}
          gl={{ antialias: true, powerPreference: "high-performance" }}
        >
          <color attach="background" args={["#030308"]} />
          <fog attach="fog" args={["#030308", 50, 200]} />
          <Suspense fallback={null}>
            <MultiverseScene
              versions={versions}
              projectId={projectId}
              currentVersionId={currentVersionId}
              onResetCameraReady={handleResetCameraReady}
              speedLevel={speedLevel}
              invertVertical={invertVertical}
              invertHorizontal={invertHorizontal}
            />
          </Suspense>
        </Canvas>
      </div>

      {/* Bottom Operating Tips */}
      <footer
        className="absolute bottom-0 left-0 right-0 z-50 text-center py-4"
        style={{
          background: "linear-gradient(to top, rgba(3,3,8,0.9), transparent)",
        }}
      >
        <p className="text-sm text-slate-500 italic font-light tracking-wide mb-2">
          "{t("quote")}"
        </p>
        <div className="text-xs text-slate-600 flex items-center justify-center gap-6">
          <span>WASD Mobile</span>
          <span>Mouse Drag Turn</span>
          <span>Space Shift</span>
          <span>ESC {t("pressEsc")}</span>
        </div>
      </footer>
    </div>
  );

  return createPortal(content, document.body);
}
