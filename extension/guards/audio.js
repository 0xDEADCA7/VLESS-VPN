// Подмена отпечатка звука. Каждое число округляется примерно до десятитысячной своей доли: это в тысячи раз тише
// самого сигнала, но крупнее отличий между компьютерами. Отметки округления у каждой страницы свои.
(globalThis.vlessGuards ??= []).push([(seed) => {
  const { apply } = Reflect;
  const start = seed % 37;
  const STEP = 1024, shift = seed % STEP; // в последних знаках числа Float32
  const done = new WeakMap(); // буфер -> уже изменённые каналы
  const channel = AudioBuffer.prototype.getChannelData;

  const wrap = (object, name, handler) => {
    object[name] = new Proxy(object[name], { apply: handler });
  };
  const addNoise = (samples) => {
    const bits = new Uint32Array(samples.buffer, samples.byteOffset, samples.length);
    for (let i = 0; i < bits.length; i++) {
      const size = bits[i] & 0x7fffffff;
      if (size < 0x00800000 || size >= 0x7f800000) continue; // ноль, бесконечность и не число
      bits[i] = bits[i] & 0x80000000 | (size + shift & -STEP) - shift;
    }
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
}, globalThis.vlessSeed, true]); // в фоновых потоках звука нет
