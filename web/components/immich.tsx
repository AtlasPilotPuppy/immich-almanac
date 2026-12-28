"use client";
import { ExternalLink } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useMe } from "@/lib/site";

const ID = /([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\.jpg$/;

/** Where this photo, or this album, is in Immich. Nothing if Immich does not say under which address people open it. */
export function useImmich() {
  const { data: me } = useMe(), at = me?.immich_at || null;
  return { at, album: (id: string | null) => (at && id ? `${at}/albums/${id}` : null), photo: (src: string) => { const id = ID.exec(src)?.[1]; return at && id && !src.includes("/face") ? `${at}/photos/${id}` : null; } };
}

/** To an album in Immich, in a tab of its own. */
export function InImmich({ album }: { album: string | null }) {
  const to = useImmich().album(album);
  return to && <Button asChild variant="outline"><a href={to} target="_blank" rel="noreferrer"><ExternalLink />Open in Immich</a></Button>;
}
