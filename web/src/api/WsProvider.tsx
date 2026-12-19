import { useCallback, useMemo, useRef, type ReactNode } from 'react';
import { useWebSocket } from './useWebSocket';
import { WsContext, type FrameHandler, type WsContextValue } from './wsContext';

/**
 * The single application-wide WebSocket (docs/ARCHITECTURE.md §12: "one real
 * WebSocket"). Mounted once at the shell, it owns the only `/ws` connection; the
 * shell and every page subscribe to its frame stream instead of each opening
 * their own socket (which registered N broadcaster slots and churned a socket on
 * every route change). Subscribers come and go with route mounts without ever
 * touching the connection.
 */
export function WsProvider({ children }: { children: ReactNode }) {
  // A stable Set of handlers; the socket's onFrame fans out to all of them. Held
  // in a ref so the useWebSocket effect never tears down when subscribers change.
  const subsRef = useRef<Set<FrameHandler>>(new Set());

  const { status } = useWebSocket({
    onFrame: (frame) => {
      for (const cb of Array.from(subsRef.current)) {
        try {
          cb(frame);
        } catch {
          /* one bad subscriber must not starve the others */
        }
      }
    },
  });

  const subscribe = useCallback((handler: FrameHandler) => {
    const subs = subsRef.current;
    subs.add(handler);
    return () => {
      subs.delete(handler);
    };
  }, []);

  const value = useMemo<WsContextValue>(() => ({ status, subscribe }), [status, subscribe]);

  return <WsContext.Provider value={value}>{children}</WsContext.Provider>;
}
