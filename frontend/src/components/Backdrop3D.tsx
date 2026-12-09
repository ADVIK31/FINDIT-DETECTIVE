import { useEffect, useRef } from 'react';
import { startTunnelAnimation } from './tunnelRenderer';

interface Backdrop3DProps {
  dimmed: boolean;
}

export function Backdrop3D({ dimmed }: Backdrop3DProps) {
  const glRef = useRef<HTMLCanvasElement | null>(null);
  const dustRef = useRef<HTMLCanvasElement | null>(null);
  const glowRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    document.body.classList.toggle('in', dimmed);
  }, [dimmed]);

  useEffect(() => {
    if (typeof window === 'undefined' || import.meta.env.MODE === 'test') return;
    return startTunnelAnimation(glRef.current, dustRef.current, glowRef.current, dimmed);
  }, [dimmed]);

  return (
    <>
      <canvas id="gl" ref={glRef} aria-hidden="true" />
      <div className="vig" aria-hidden="true" />
      <canvas id="dust" ref={dustRef} aria-hidden="true" />
      <div id="glow" ref={glowRef} aria-hidden="true" />
    </>
  );
}
