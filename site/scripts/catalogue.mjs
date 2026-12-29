// What the catalogue holds, counted from its own files each time the site is built, so that no page has a number typed into it.
import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';

/** The site is built in its own folder. A path from this file would not hold: the build moves it. */
const folder = join(process.cwd(), '../catalog/sources');
const text = readdirSync(folder).filter((f) => f.endsWith('.yaml')).map((f) => readFileSync(join(folder, f), 'utf8')).join('\n');
const count = (pattern) => text.match(pattern)?.length ?? 0;
const sources = count(/^\w+:$/gm);
/** `XX` and `EU` are entries of no one country. */
const countries = new Set([...text.matchAll(/^ {2}country: "?([A-Z]{2})/gm)].map(([, code]) => code).filter((code) => !['XX', 'EU'].includes(code)));

export const COUNTS = { sources, countries: countries.size, read: sources - count(/^ {2}not_filled:/gm) };
