// Shared by the facet engine (engine.worker.js) and the page, which marks the matched word.
// Type of working: the recorded working type (only some sources record one) or a word in the
// site's name. Said in the interface; nothing is inferred beyond these words.
export const KINDS = [
  ["shaft", "Shaft", /\bshafts?\b|\bunderground\b/, "UNDERGROUND"],
  ["adit", "Adit", /\badits?\b|\btunnels?\b/, null],
  ["alluvial", "Alluvial", /\balluvials?\b|\bdeep leads?\b|\bsluic/, "ALLUVIAL"],
  ["diggings", "Diggings", /\bdiggings?\b|\brush\b/, "DIGGINGS"],
  ["opencut", "Open cut", /\bopen ?cut\b|\bpits?\b/, "OPEN_CUT"],
  ["quarry", "Quarry", /\bquarr(y|ies)\b/, "QUARRY"],
  ["battery", "Battery", /\bbattery\b|\bmills?\b|\bsmelter\b|\bcyanide\b|\btreatment\b/, null],
];
