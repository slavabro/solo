// A stand-in for the `react` module, enough to run a hook under node with no npm dependency: useState, useEffect and
// useRef over one component, plus `render`/`unmount`, the test's own way to mount it. The client conformance maps it
// in as `react` when it runs react.js.
let current = null;

const changed = (a, b) => !a || a.length !== b.length || a.some((x, i) => x !== b[i]);

export function render(component) {
  const inst = { hooks: [], pending: [], out: null };
  inst.run = () => {
    current = inst;
    inst.i = 0;
    try { inst.out = component(); } finally { current = null; }
    const due = inst.pending;
    inst.pending = [];
    for (const effect of due) effect();
  };
  inst.run();
  return inst;
}

export function unmount(inst) {
  for (const hook of inst.hooks) if (hook && hook.effect && hook.cleanup) hook.cleanup();
}

export function useState(initial) {
  const inst = current, i = inst.i++;
  if (!(i in inst.hooks)) inst.hooks[i] = { value: initial };
  const hook = inst.hooks[i];
  const set = (v) => { hook.value = typeof v === "function" ? v(hook.value) : v; inst.run(); };
  return [hook.value, set];
}

export function useRef(initial) {
  const inst = current, i = inst.i++;
  if (!(i in inst.hooks)) inst.hooks[i] = { current: initial };
  return inst.hooks[i];
}

export function useEffect(fn, deps) {
  const inst = current, i = inst.i++;
  const prev = inst.hooks[i];
  if (prev && !changed(prev.deps, deps)) return;
  const hook = inst.hooks[i] = { effect: true, deps, cleanup: prev && prev.cleanup };
  inst.pending.push(() => {
    if (hook.cleanup) hook.cleanup();
    hook.cleanup = fn() || null;
  });
}
