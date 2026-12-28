import type { MetadataRoute } from "next";

export const dynamic = "force-static";

/** For a phone that puts the page on its home screen. */
export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "Almanac", short_name: "Almanac", start_url: "/", display: "standalone", background_color: "#ffffff", theme_color: "#2370cd",
    icons: [192, 512].map((n) => ({ src: `/icon-${n}.png`, sizes: `${n}x${n}`, type: "image/png" })),
  };
}
