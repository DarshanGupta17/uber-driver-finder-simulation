const WsHub = (() => {
  let socket = null;
  const listeners = new Map();

  function connect() {
    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    socket = new WebSocket(`${proto}//${location.host}/ws`);
    socket.onmessage = (ev) => {
      let msg;
      try {
        msg = JSON.parse(ev.data);
      } catch {
        return;
      }
      const set = listeners.get(msg.type);
      if (set) set.forEach((fn) => fn(msg.data));
    };
    socket.onclose = () => {
      setTimeout(connect, 1500);
    };
  }

  function on(type, fn) {
    if (!listeners.has(type)) listeners.set(type, new Set());
    listeners.get(type).add(fn);
    return () => listeners.get(type).delete(fn);
  }

  return { connect, on };
})();