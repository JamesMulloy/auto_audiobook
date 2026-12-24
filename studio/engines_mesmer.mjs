// Local Node worker for MesmerTools Paradee and the nine Phonon students.
// Both use the same Misaki alphabet, so they share one compact v3 lexicon.
import { readFileSync } from "node:fs";
import { createInterface } from "node:readline";
import { pathToFileURL } from "node:url";

const load = file => import(pathToFileURL(file).href);
const { splitSentences } = await load("v3/paradee.mjs");
const { parsePlx2 } = await load("v3/frontend/plx2.mjs");
const { useFullLexicon, g2p } = await load("v3/frontend/misaki_lite.mjs");
const { setEspeak } = await load("v3/frontend/espeak_chain.mjs");
const { toMisaki } = await load("v3/frontend/misaki.js");
const { loadTokenizer, tokenize } = await load("v3/frontend/tokenizer.mjs");
const { normJoin, joinParts } = await load("pv/flow.mjs");

const tokenizer = JSON.parse(readFileSync("v3/frontend/tokenizer.json", "utf8"));
await loadTokenizer(tokenizer);
const lexicon = parsePlx2(readFileSync("v3/frontend/us.plx2"), {
  wasmBytes: readFileSync("v3/frontend/plx2_nn.wasm"),
});
// Match the Paradee v3 front end. Its local neural G2P handles unfamiliar names.
setEspeak(async () => ({ phonemize: async word => word }));

const pause = {
  edwin: .92, hugh: .898, trevor: .905, miles: .597, maeve: .756,
  bryony: .75, hadley: .496, everly: .741, wren: .787, heart: 1,
};
const cache = new Map();
async function voice(id) {
  if (!Object.hasOwn(pause, id)) throw new Error("Unrecognized Mesmer voice.");
  if (!cache.has(id)) {
    const heart = id === "heart";
    const path = heart ? "v3" : "pv";
    const { createEngine, relaxedSimdSupported } = await load(path + "/engine/pdn.mjs");
    const wasm = path + "/engine/" + (relaxedSimdSupported() ? "pdn_r" : "pdn") + ".wasm";
    const name = id === "wren" ? "default" : id;
    const model = heart ? "v3/models/v2g_v3.pdn" : "voices/" + name + ".pdn";
    cache.set(id, await createEngine(model, { wasm, int8: heart ? 2 : false }));
  }
  return cache.get(id);
}

// Map whole terms (including multiword names) to single temporary dictionary
// keys so the surrounding words still see the next vowel or consonant.
function applyDictionary(text, ipa) {
  const overrides = new Map();
  const keys = Object.keys(ipa).filter(Boolean).sort((a, b) => b.length - a.length);
  if (keys.length) {
    const escaped = keys.map(word => word.replace(/[.*+?^$()|[\]\\]/g, "\\$&"));
    const pattern = new RegExp("(?<![\\p{L}\\p{N}_])(?:" + escaped.join("|") + ")(?![\\p{L}\\p{N}_])", "gu");
    let prefix = "zzvoice";
    while (text.includes(prefix)) prefix += "z";
    text = text.replace(pattern, word => {
      const raw = ipa[word].replace(/[/.[\]\u0361]/g, "").replaceAll("g", "ɡ").replaceAll("əʊ", "oʊ");
      // IPA places stress before the syllable. Misaki puts it immediately before the vowel.
      const phonemes = toMisaki(raw).replace(/([ˈˌ])([bdfhjklmnpstvwzðŋɡɹTʃʒʤʧθ]+)/gu, "$2$1");
      if (!phonemes.trim() || Array.from(phonemes).some(p => !Object.hasOwn(tokenizer.model.vocab, p))) {
        throw new Error("Mesmer cannot pronounce this IPA entry for " + word + ". Use a phonetic spelling instead.");
      }
      const key = prefix + String(overrides.size).replace(/\d/g, d => String.fromCharCode(97 + Number(d))) + "q";
      overrides.set(key, phonemes);
      return key;
    });
  }
  useFullLexicon({
    has: word => overrides.has(word) || lexicon.has(word),
    get: word => overrides.get(word) ?? lexicon.get(word),
    raw: word => overrides.get(word) ?? lexicon.raw(word),
  }, new Map());
  return text;
}

function intonation(instruct) {
  if (/\b(whisper\w*|soft\w*|quiet\w*|somber|sad\w*|subdued|flat|calm\w*)\b/i.test(instruct)) return .79;
  if (/\b(shout\w*|loud\w*|urgent\w*|excited\w*|angry|furious|bright|happy|joy\w*)\b/i.test(instruct)) return 1.27;
  if (/\b(curious|surpris\w*|question\w*|tense)\b/i.test(instruct)) return 1.13;
  return 1;
}

async function synth({ id, text, ipa, seed, instruct }) {
  const engine = await voice(id);
  engine.setAlpha?.(intonation(instruct));
  const parts = [];
  for (const sentence of splitSentences(applyDictionary(text, ipa))) {
    const normalized = sentence.normalize("NFD").replace(/\p{M}/gu, "")
      .replace(/[Ææ]/g, "ae").replace(/[Œœ]/g, "oe").replace(/[Øø]/g, "o")
      .replace(/[ÞþÐð]/g, "th").replace(/[Łł]/g, "l").replaceAll("ß", "ss");
    if (/[^\P{L}a-zA-Z]/u.test(normalized)) {
      throw new Error("Mesmer reads English text. Use a Qwen voice or supply a phonetic spelling for this line.");
    }
    let phones = await g2p(normalized);
    while (phones.length) {
      let n = Math.min(phones.length, 480);
      if (n < phones.length && phones.lastIndexOf(" ", n) > 0) n = phones.lastIndexOf(" ", n);
      const ids = tokenize(phones.slice(0, n));
      if (ids.length > 2) parts.push(engine.part(ids, 1, seed++, 0, 1).samples);
      phones = phones.slice(n).trimStart();
    }
  }
  const samples = joinParts(parts, normJoin({ gapScale: pause[id] }));
  if (!samples.length) throw new Error("No readable English words. Check the script or select Qwen.");
  const pcm = Buffer.allocUnsafe(2 * samples.length);
  for (let i = 0; i < samples.length; i++) {
    pcm.writeInt16LE(Math.round(32767 * Math.max(-1, Math.min(1, samples[i]))), 2 * i);
  }
  return pcm;
}

for await (const request of createInterface({ input: process.stdin, crlfDelay: Infinity })) {
  try {
    const pcm = await synth(JSON.parse(request));
    process.stdout.write(JSON.stringify({ size: pcm.length }) + "\n");
    process.stdout.write(pcm);
  } catch (error) {
    process.stdout.write(JSON.stringify({ error: error.message }) + "\n");
  }
}
