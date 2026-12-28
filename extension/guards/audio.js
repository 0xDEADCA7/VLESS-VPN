// Подмена отпечатка звука. Изменения в миллион раз тише самого сигнала.
(globalThis.vlessGuards ??= []).push([() => {
  const seed = crypto.getRandomValues(new Uint32Array(1))[0];
  const { apply } = Reflect;
  const factor = 1 + (1 + seed % 997) * 1e-7;
  const start = seed % 37;
  const done = new WeakMap(); // буфер -> уже изменённые каналы
  const channel = AudioBuffer.prototype.getChannelData;

  const wrap = (object, name, handler) => {
    object[name] = new Proxy(object[name], { apply: handler });
  };
  const addNoise = (samples) => {
    for (let i = start; i < samples.length; i += 37) samples[i] *= factor;
  };
  function touch(buffer, index) {
    const samples = apply(channel, buffer, [index]);
    if (!done.has(buffer)) done.set(buffer, new Set());
    if (!done.get(buffer).has(index)) {
      done.get(buffer).add(index);
      addNoise(samples);
    }
    return samples;
  }

  wrap(AudioBuffer.prototype, "getChannelData", (target, self, args) =>
    self instanceof AudioBuffer && args[0] < self.numberOfChannels ? touch(self, args[0] | 0) : apply(target, self, args));
  wrap(AudioBuffer.prototype, "copyFromChannel", (target, self, args) => {
    if (self instanceof AudioBuffer && args[1] < self.numberOfChannels) touch(self, args[1] | 0);
    return apply(target, self, args);
  });
  for (const name of ["getFloatFrequencyData", "getFloatTimeDomainData"]) {
    wrap(AnalyserNode.prototype, name, (target, self, args) => {
      apply(target, self, args);
      addNoise(args[0]);
    });
  }
  for (const name of ["getByteFrequencyData", "getByteTimeDomainData"]) {
    wrap(AnalyserNode.prototype, name, (target, self, args) => {
      apply(target, self, args);
      for (let i = start; i < args[0].length; i += 37) args[0][i] = args[0][i] & 254 | seed >>> i % 31 & 1;
    });
  }
}, undefined, true]); // в фоновых потоках звука нет
