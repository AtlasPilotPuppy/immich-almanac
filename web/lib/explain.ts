import type { Price } from "@/lib/api";

/** What each paid step does, in plain words. The key is that of the price list. */
export const EXPLAIN: Record<Price["rows"][number]["key"], { gets: string; sends: string; why: string }> = {
  score: { gets: "Each photo gets a mark from 0 to 10 for its quality, and one for what it expresses. From these the album photos and the ones worth a print are picked.",
    sends: "One small copy of the best photo of each view. Not the repeated shots, and nothing that was held back.", why: "A small, cheap model marks every photo. A second one is asked only when the first is close to the line between in and out." },
  label: { gets: "What you did and saw on each occasion: a hike, a birthday, a lake. An occasion is a stretch of photos taken together. Titles, tags and big days are built on this.",
    sends: "One contact sheet for each occasion: up to 12 small photos on one page.", why: "A second model is asked only when the first was not sure." },
  occasion: { gets: "A few sentences about each occasion. They are also what the album texts are made from later.", sends: "The contact sheet again, with date, place, weather and labels, and first names where people allow it.",
    why: "A mid-size model writes. A small one then checks the text against the facts." },
  photo_top: { gets: "A caption for each key picture: the few photos that stand for a trip. How many depends on how special the trip is, and you can change the number on its page.",
    sends: "The key picture by itself, a little larger, with what is known about the occasion.", why: "Only special trips get the best and dearest writer. Long trips, big days, celebrations and standout moments make one special." },
  photo: { gets: "The same captions for key pictures, for ordinary trips such as a quiet weekend.", sends: "The key picture by itself, a little larger, with what is known about the occasion.", why: "The mid-size writer is good enough here, and much cheaper." },
  album_top: { gets: "The title and description of the album: one for the trip, and one for each of its parts and big days.", sends: "Only text: what was written about the occasions. No photos.", why: "The best writer, for special trips only." },
  album: { gets: "The title and description of the album, for ordinary trips.", sends: "Only text: what was written about the occasions. No photos.", why: "The mid-size writer." },
};
export const LATER = "The same work at half price where the provider offers it, if the answers may take up to a day. This is not built yet: the price is only there to compare.";
export const RUN = [
  ["Sort", "Free, on this server. Finds trips and occasions, puts repeated shots together, and takes out received pictures, screenshots, documents and what looks private."],
  ["See the price", "The exact price and who gets what. Nothing is sent until you press Start and set a limit."],
  ["Score", "A small model marks the best photo of each view."],
  ["Label", "A model says what each occasion was, from one contact sheet."],
  ["Write", "Titles, descriptions and captions, made from the labels. The result waits under Trips."],
] as const;
