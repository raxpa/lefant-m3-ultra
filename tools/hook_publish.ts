import Java from "frida-java-bridge";

const HOOK_RE = /publishDps|publishDpsWithCodes|sendDps|sendDpData|sendDataPoint|sendCommand|putDpData|writeDp|sendMqtt|publishMqtt|sendRawData|sendLaser|sendLocalShort|sendData/i;
const PKG_RE = /^(com\.thingclips|com\.tuya|com\.yunshi|com\.alibaba|com\.aliyun)/;
const CLS_RE = /Device|Dp|Publish|Command|Mqtt|Control|Panel|Robot|Vacuum/i;

function argStr(a: any): string {
  if (a === null || a === undefined) return "null";
  try {
    const s = String(a);
    return s.length > 400 ? s.slice(0, 400) + "…" : s;
  } catch {
    return "?";
  }
}

setTimeout(() => {
  Java.perform(() => {
    // 1) solo i nomi: veloce
    const names = Java.enumerateLoadedClassesSync()
      .filter((n: string) => PKG_RE.test(n) && CLS_RE.test(n));
    send({ type: "info", msg: `${names.length} classi candidate` });

    // 2) Java.use + hook solo su quelle
    const hooked: string[] = [];
    for (const name of names) {
      let klass: any;
      try { klass = Java.use(name); } catch { continue; }
      let methods: any[];
      try { methods = klass.class.getDeclaredMethods(); } catch { continue; }
      for (const m of methods) {
        const mn = m.getName();
        if (!HOOK_RE.test(mn)) continue;
        try {
          const mset = klass[mn];
          if (!mset || !mset.overloads) continue;
          for (const ov of mset.overloads) {
            try {
              ov.implementation = function (this: any, ...args: any[]) {
                send({ type: "call", m: `${name}.${mn}`, args: args.map(argStr) });
                return ov.apply(this, args);
              };
            } catch { }
          }
          hooked.push(`${name}.${mn}`);
        } catch { }
      }
    }
    send({ type: "done", hooked });
  });
}, 100);
