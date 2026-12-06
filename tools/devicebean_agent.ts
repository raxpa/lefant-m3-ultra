// Enumerazione dei DeviceBean caricati dall'app Lefant (OEM Tuya/ThingClips).
// Per ogni device invia {type:"device", name, device_id, local_key, mac},
// alla fine {type:"complete"}. Su errore {type:"error", error}.
import Java from "frida-java-bridge";

(function () {
  var classes = [
    "com.thingclips.smart.sdk.bean.DeviceBean",
    "com.tuya.smart.sdk.bean.DeviceBean",
    "com.thingclips.smart.interior.device.bean.DeviceRespBean",
    "com.tuya.smart.interior.device.bean.DeviceRespBean"
  ];
  var seen: { [key: string]: boolean } = {};
  var pending = classes.length;
  var finished = false;

  function oneDone() {
    pending -= 1;
    if (pending <= 0 && !finished) {
      finished = true;
      send({ type: "complete" });
    }
  }

  if (!Java.available) {
    send({ type: "error", error: "Java bridge non disponibile in questo processo" });
    send({ type: "complete" });
    return;
  }

  Java.perform(function () {
    classes.forEach(function (cls) {
      try {
        Java.choose(cls, {
          onMatch: function (d) {
            try {
              var id = String(d.getDevId() || "");
              var key = String(d.getLocalKey() || "");
              var name = "", mac = "";
              try { name = String(d.getName() || ""); } catch (e) {}
              try { mac = String(d.getMac() || ""); } catch (e) {}
              if (id && key && !seen[id]) {
                seen[id] = true;
                send({ type: "device", name: name, device_id: id, local_key: key, mac: mac });
              }
            } catch (e) {}
          },
          onComplete: oneDone
        });
      } catch (e) {
        oneDone();
      }
    });
  });
})();
