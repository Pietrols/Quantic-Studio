// Reference answers of avr8js (MIT licence, https://github.com/wokwi/avr8js) for test_avr_core.py.
// Run in a folder of its own, outside this repository:
//     npm install avr8js@0.21.2 && node make_avr8js_reference.mjs > avr8js-reference.json
// Every case is made from its number with xorshift32, so that only the answers have to be stored.
import { CPU, avrInstruction } from 'avr8js';

const next = (s) => { s ^= s << 13; s >>>= 0; s ^= s >>> 17; s ^= s << 5; return s >>> 0; };
const hash = (seed) => { let s = (Math.imul(seed + 1, 2654435761) ^ 0x5bd1e995) >>> 0 || 1; for (let k = 0; k < 4; k++) s = next(s); return () => (s = next(s)); };

// [name, fixed bits, mask of the fixed bits]
const KINDS = Object.entries({
  add: [0x0c00, 0xfc00], adc: [0x1c00, 0xfc00], sub: [0x1800, 0xfc00], sbc: [0x0800, 0xfc00], cp: [0x1400, 0xfc00], cpc: [0x0400, 0xfc00], cpse: [0x1000, 0xfc00], and: [0x2000, 0xfc00], eor: [0x2400, 0xfc00],
  or: [0x2800, 0xfc00], mov: [0x2c00, 0xfc00], mul: [0x9c00, 0xfc00], cpi: [0x3000, 0xf000], sbci: [0x4000, 0xf000], subi: [0x5000, 0xf000], ori: [0x6000, 0xf000], andi: [0x7000, 0xf000], ldi: [0xe000, 0xf000],
  movw: [0x0100, 0xff00], muls: [0x0200, 0xff00], mulsu: [0x0300, 0xff88], fmul: [0x0308, 0xff88], fmuls: [0x0380, 0xff88], fmulsu: [0x0388, 0xff88], ldd_z: [0x8000, 0xd208], ldd_y: [0x8008, 0xd208], std_z: [0x8200, 0xd208], std_y: [0x8208, 0xd208],
  lds: [0x9000, 0xfe0f], ld_zp: [0x9001, 0xfe0f], ld_mz: [0x9002, 0xfe0f], lpm_z: [0x9004, 0xfe0f], lpm_zp: [0x9005, 0xfe0f], ld_yp: [0x9009, 0xfe0f], ld_my: [0x900a, 0xfe0f], ld_x: [0x900c, 0xfe0f], ld_xp: [0x900d, 0xfe0f], ld_mx: [0x900e, 0xfe0f], pop: [0x900f, 0xfe0f],
  sts: [0x9200, 0xfe0f], st_zp: [0x9201, 0xfe0f], st_mz: [0x9202, 0xfe0f], st_yp: [0x9209, 0xfe0f], st_my: [0x920a, 0xfe0f], st_x: [0x920c, 0xfe0f], st_xp: [0x920d, 0xfe0f], st_mx: [0x920e, 0xfe0f], push: [0x920f, 0xfe0f],
  com: [0x9400, 0xfe0f], neg: [0x9401, 0xfe0f], swap: [0x9402, 0xfe0f], inc: [0x9403, 0xfe0f], asr: [0x9405, 0xfe0f], lsr: [0x9406, 0xfe0f], ror: [0x9407, 0xfe0f], dec: [0x940a, 0xfe0f], bset: [0x9408, 0xff8f], bclr: [0x9488, 0xff8f],
  jmp: [0x940c, 0xffff], call: [0x940e, 0xffff], ijmp: [0x9409, 0xffff], icall: [0x9509, 0xffff], ret: [0x9508, 0xffff], reti: [0x9518, 0xffff], lpm: [0x95c8, 0xffff], nop: [0, 0xffff],
  adiw: [0x9600, 0xff00], sbiw: [0x9700, 0xff00], cbi: [0x9800, 0xff00], sbic: [0x9900, 0xff00], sbi: [0x9a00, 0xff00], sbis: [0x9b00, 0xff00], in: [0xb000, 0xf800], out: [0xb800, 0xf800],
  rjmp: [0xc000, 0xf000], rcall: [0xd000, 0xf000], brbs: [0xf000, 0xfc00], brbc: [0xf400, 0xfc00], bld: [0xf800, 0xfe08], bst: [0xfa00, 0xfe08], sbrc: [0xfc00, 0xfe08], sbrs: [0xfe00, 0xfe08],
});
const STRAIGHT = 'add adc sub sbc cp cpc and eor or mov mul cpi sbci subi ori andi ldi movw muls mulsu fmul fmuls fmulsu com neg swap inc asr lsr ror dec adiw sbiw bld bst bset bclr'.split(' ');

function prepare(rand, flash) {
  const cpu = new CPU(flash, 0x800);
  for (let a = 0; a < 0x900; a++) cpu.data[a] = rand() >>> 24;
  // Pointers go into the memory, now and then into the registers and peripherals. Often two registers are equal, so that zero and carry occur.
  for (const p of [26, 28, 30]) { const a = (rand() >>> 8) % 8 ? 0x140 + (rand() >>> 8) % 0x700 : 2 + (rand() >>> 8) % 0xa0; cpu.data[p] = a & 255; cpu.data[p + 1] = a >> 8; }
  for (let k = 0; k < 4; k++) cpu.data[(rand() >>> 8) % 26] = cpu.data[(rand() >>> 8) % 26];
  for (let k = 0; k < 4; k++) cpu.data[(rand() >>> 8) % 26] = [0, 1, 127, 128, 255][(rand() >>> 8) % 5];
  cpu.dataView.setUint16(0x5d, 0x200 + (rand() >>> 8) % 0x600, true);
  cpu.data[0x5f] = rand() >>> 24;
  return cpu;
}

const cases = [];
KINDS.forEach(([, [fixed, mask]], kind) => {
  for (let n = 0; n < 24; n++) {
    const seed = kind * 1000 + n, rand = hash(seed);
    const flash = new Uint16Array(0x4000);
    for (let k = 0; k < 64; k++) flash[(rand() >>> 8) % 0x4000] = rand() >>> 16;
    const pc = 200 + (rand() >>> 8) % 0x3e00;
    flash[pc] = fixed | ((rand() >>> 16) & ~mask);
    flash[pc + 1] = kind % 2 || n % 3 ? rand() >>> 16 : 0x9000;
    if (/^(lds|sts)$/.test(KINDS[kind][0])) flash[pc + 1] = 0x100 + (rand() >>> 8) % 0x800;
    if (/^(jmp|call)$/.test(KINDS[kind][0])) flash[pc + 1] &= 0x3fff;
    const cpu = prepare(rand, flash);
    cpu.pc = pc; cpu.cycles = 0;
    const before = cpu.data.slice();
    avrInstruction(cpu);
    const changes = [];
    for (let a = 0; a < 0x900; a++) if (cpu.data[a] !== before[a]) changes.push(a, cpu.data[a]);
    cases.push([seed, cpu.pc & 0x3fff, cpu.cycles, ...changes]);
  }
});

const programs = [];
for (let n = 0; n < 150; n++) {
  const seed = 500000 + n, rand = hash(seed), flash = new Uint16Array(0x4000);
  for (let k = 0; k < 120; k++) { const [fixed, mask] = Object.fromEntries(KINDS)[STRAIGHT[(rand() >>> 8) % STRAIGHT.length]]; flash[k] = fixed | ((rand() >>> 16) & ~mask); }
  const cpu = prepare(rand, flash);
  cpu.pc = 0; cpu.cycles = 0;
  for (let k = 0; k < 120; k++) avrInstruction(cpu);
  programs.push([seed, cpu.pc, cpu.cycles, cpu.data[0x5f], Buffer.from(cpu.data.slice(0, 32)).toString('hex')]);
}
console.log(JSON.stringify({ source: 'avr8js 0.21.2', kinds: KINDS.map(([name, [fixed, mask]]) => [name, fixed, mask]), straight: STRAIGHT, cases, programs }));
