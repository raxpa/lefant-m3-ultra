// Sonda: elenca le classi caricate che contengono "DeviceBean" nel nome.
import Java from "frida-java-bridge";

Java.perform(function () {
  var found: string[] = [];
  Java.enumerateLoadedClasses({
    onMatch: function (name: string) {
      if (/device.*bean|bean.*device/i.test(name)) found.push(name);
    },
    onComplete: function () {
      send({ type: "classes", classes: found });
      send({ type: "complete" });
    },
  });
});
