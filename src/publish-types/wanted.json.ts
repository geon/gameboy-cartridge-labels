// Types for wanted.json: the cartridges that need more good label photos (each game and region group should have
// about 3 good ones), the closest to enough first; games with no photo at all last.
// Usage: import type { Wanted } from "./wanted.json.ts";

/** A print's persistent id (as in index.json), e.g. "DMG-APSJ-JPN-lisa". */
export type PrintId = string;

/** The label shape: Game Boy, Game Boy Color, Game Boy Advance. */
export type Shape = "dmg" | "cgb" | "agb";

export interface Source {
  /** Where the photo came from (a source name, e.g. "ebay-search"). */
  source?: string | null;
  page_url?: string | null;
  image_url?: string | null;
}

export interface SearchLink {
  /** "Google Lens" (by the print's label photo, published in label-photos/), or "Google Images: AGB-AAKJ-JPN". */
  label: string;
  url: string;
}

export interface WantedPrint {
  /** The print, or null for a game and region group with no print (no label photo) yet. */
  print: PrintId | null;
  /** The release's id in the game database, e.g. "AGB-AAKJ". */
  release: string;
  /** The game's id in the game database (shared by its releases in every region). */
  game: string;
  /** The game's title (the database's). */
  title: string;
  system: Shape;
  /** Free text telling prints of one serial apart; null when none. */
  tag: string | null;
  /** The region group: "JPN", "USA", "EUR", or another region; null when unknown. */
  region: string | null;
  /** The print's serial, else the release's serials in its region group. */
  serials: string[];
  /** The label photos' credit: a good photo counts 1, a medium one less, a bad one 0. */
  credit: number;
  /** Credit short of the 3 wanted. */
  short: number;
  /** Good label photos still needed, about. */
  needed: number;
  /** Usable photos the game (in this region, by this title) is short of its first image, 1 to 3; 0 when it has one. The list is ordered by it, those with an image last. */
  photos_to_image: number;
  /** Whether any version of the game (any region or title) has an image. */
  game_has_image: boolean;
  /** Label photos it has. */
  photos: number;
  /** Whether its label photos agree (same serial read, no tile differing); null for fewer than two. */
  agree: boolean | null;
  /** The lowest resolution among its label photos, pixels per millimetre; null with none. */
  px_per_mm: number | null;
  /** Where its label photos came from, one per label photo. */
  sources: Source[];
  /** The label photo the Google Lens search uses (a path in the published folder, e.g. "label-photos/AGB-AAKJ-JPN-lisa.jpg"); absent without one. */
  lens_image?: string;
  /** That image's width and height in pixels; absent without one. */
  lens_size?: [number, number];
  /** Searches that may find more photos: a Google Lens search for the best print of each game, title and region group; Google Images by serial and by "gameboy cartridge <title>" for a group with no print (print null); else none. */
  search: SearchLink[];
}

export type Wanted = WantedPrint[];

export default Wanted;
