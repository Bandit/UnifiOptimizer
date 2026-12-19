import { createContext, useContext, useEffect, useRef } from 'react';
import type { WsStatus } from './useWebSocket';
import type { WsFrame } from './types';

/** The shared socket's context and the hooks that read it. <WsProvider> fills
 *  it; kept apart from WsProvider.tsx so that file exports only a component
 *  (react-refresh/only-export-components). */

export type FrameHandler = (frame: WsFrame) => void;

export interface WsContextValue {
  status: WsStatus;
  /** Register a frame handler; returns an unsubscribe. */
  subscribe: (handler: FrameHandler) => () => void;
}

export const WsContext = createContext<WsContextValue | null>(null);

/** Live connection status of the one shared socket. */
export function useWsStatus(): WsStatus {
  return useContext(WsContext)?.status ?? 'closed';
}

/**
 * Subscribe to the shared socket's frames for the lifetime of the calling
 * component. The handler is held in a ref, so a changing callback never
 * re-subscribes and the subscription is stable across renders.
 */
export function useWsFrames(onFrame: FrameHandler): void {
  const ctx = useContext(WsContext);
  const handlerRef = useRef(onFrame);
  useEffect(() => {
    handlerRef.current = onFrame;
  });
  useEffect(() => {
    if (!ctx) return;
    return ctx.subscribe((frame) => handlerRef.current(frame));
  }, [ctx]);
}
