// The component binding: `useLive(reads)` gives a component the latest value of each read and the page's state.
// A value that arrives while the person has an unsent edit in the part is held back and offered (`pending`).
import { useEffect, useRef, useState } from "react";
import { connect, holds } from "./client.js";

export function useLive(reads, { url = "/live", part = null } = {}) {
  const [values, setValues] = useState({});
  const [pending, setPending] = useState({});
  const [state, setState] = useState({ state: "connecting", at: null });
  const held = useRef({});
  useEffect(() => {
    const link = connect({
      url, reads, visible: !document.hidden,
      env: {
        timer: (fn, ms) => setTimeout(fn, ms),
        clear: (h) => clearTimeout(h),
        onState: setState,
        onPush: (push) => {
          const busy = part && part.current && holds(part.current, document.activeElement);
          if (busy) { held.current[push.key] = push.value; setPending({ ...held.current }); return; }
          if (push.key in held.current) {  // a newer value than the one held back: the held one is never shown
            delete held.current[push.key];
            setPending({ ...held.current });
          }
          setValues((v) => ({ ...v, [push.key]: push.value }));
        },
      },
    });
    const onVisible = () => link.visible(!document.hidden);
    document.addEventListener("visibilitychange", onVisible);
    return () => { document.removeEventListener("visibilitychange", onVisible); link.close(); };
  }, [url, reads.join("|")]);
  const show = () => { setValues((v) => ({ ...v, ...held.current })); held.current = {}; setPending({}); };
  return { values, state, updated: Object.keys(pending).length > 0, show };
}
