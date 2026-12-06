// Sonda istanze: cerca oggetti "bean" in heap e dumpa i getter che
// restituiscono devId / localKey / mac / nome.
import Java from "frida-java-bridge";

Java.perform(function () {
  var candidates = [
    "com.thingclips.smart.sdk.bean.DeviceBean",
    "com.thingclips.smart.interior.device.bean.DeviceRespBean",
    "com.yunshi.robotlife.bean.DeviceDetailBean",
    "com.yunshi.robotlife.bean.HomeDeviceInfoBean",
    "com.yunshi.robotlife.bean.DeviceFunConfigBean",
    "com.yunshi.robotlife.bean.DeviceDetail",
    "com.yunshi.robotlife.bean.DeviceInfoCoolkitBean",
  ];
  var getters = ["getDevId", "getDeviceId", "getDevid", "getLocalKey", "getName",
                 "getMac", "getDeviceMac", "getIp", "getUuid", "getThird_dev_id",
                 "getThirdDevId", "getmThridDevId", "getProductId", "getCategory"];

  var pending = candidates.length;
  function oneDone() { if (--pending === 0) send({ type: "complete" }); }

  candidates.forEach(function (cls) {
    try {
      var hits = 0;
      Java.choose(cls, {
        onMatch: function (obj) {
          try {
            var out: { [k: string]: string } = {};
            getters.forEach(function (g) {
              try {
                var fn = obj[g];
                if (fn) {
                  var v = fn.call(obj);
                  if (v !== null && v !== undefined && String(v) !== "") out[g] = String(v);
                }
              } catch (e) {}
            });
            hits++;
            send({ type: "instance", cls: cls, fields: out });
          } catch (e) {}
        },
        onComplete: function () {
          send({ type: "info", cls: cls, hits: hits });
          oneDone();
        },
      });
    } catch (e) {
      oneDone();
    }
  });
});
