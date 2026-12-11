/**
 * Markdown for chat answers and panels, drawn by Streamdown: GFM, KaTeX math,
 * Shiki-highlighted code with copy, unterminated markdown completed while it
 * streams, links hardened, and each block's direction read from its own
 * letters (an Arabic paragraph reads right to left).
 *
 * Highlighting (Shiki) and math (KaTeX) are downloaded the first time an
 * answer needs them; until then a code block shows unhighlighted.
 *
 * Pictures: an answer loads by itself only a picture MIZAN stored. A picture's
 * address is written by the model, which may have read a planted instruction,
 * and the browser fetching it would send whatever the address holds to whoever
 * serves it. Even a path on MIZAN's own origin can reach someone else: a
 * project preview (`/api/workspaces/preview/…`) forwards the request to another
 * person's sandbox and passes its redirects on. So only one of the person's
 * stored images (`/api/media/<SHA-256>`, exactly) and a `data:` picture show;
 * any other picture is a "Picture from <host>" control that loads that one
 * picture on a click (no referrer), never while the answer is still arriving,
 * and nothing remembers the choice. `<source srcset>` is dropped.
 */
import { createContext, memo, useContext, useEffect, useMemo, useState, useSyncExternalStore } from "react";
import type { ComponentProps } from "react";
import { ImageIcon } from "lucide-react";
import {
  Streamdown,
  defaultRehypePlugins,
  defaultUrlTransform,
  type Components,
  type PluginConfig,
} from "streamdown";
import "streamdown/styles.css";
import { Button } from "@/components/ui/button";

let plugins: PluginConfig = {};
const listeners = new Set<() => void>();
const loading = new Set<keyof PluginConfig>();

function load(kind: "code" | "math") {
  if (loading.has(kind)) return;
  loading.add(kind);
  const module = kind === "code"
    ? import("@streamdown/code").then((m) => ({ code: m.code }))
    : import("./markdownMath").then((m) => ({ math: m.math }));
  module
    .then((loaded) => {
      plugins = { ...plugins, ...loaded };
      listeners.forEach((listener) => listener());
    })
    .catch(() => loading.delete(kind));
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

const FENCE = /```|~~~/;
const MATH = /\$|\\\(|\\\[/;

function usePlugins(content: string): PluginConfig {
  const wantsCode = FENCE.test(content);
  const wantsMath = MATH.test(content);
  useEffect(() => {
    if (wantsCode) load("code");
    if (wantsMath) load("math");
  }, [wantsCode, wantsMath]);
  return useSyncExternalStore(subscribe, () => plugins);
}

/** A picture carried in the answer itself: no request leaves the page. */
const DATA_PICTURE = /^data:image\/(?:png|jpe?g|gif|webp);base64,[a-z0-9+/=\s]+$/i;

type Sanitize = [unknown, { protocols?: Record<string, string[]>; attributes?: Record<string, unknown[]> }];

/**
 * Streamdown's own rehype chain, with two changes to its sanitize schema:
 * `data:` may stand in an image's `src` (the picture rule below decides what
 * shows), and `<source>` keeps no `srcset`, which would load a picture from
 * an address no component sees.
 */
const rehypePlugins = (() => {
  const { raw, sanitize, harden } = defaultRehypePlugins;
  const [plugin, schema] = sanitize as unknown as Sanitize;
  const protocols = schema.protocols ?? {};
  const attributes = schema.attributes ?? {};
  const narrowed = {
    ...schema,
    protocols: { ...protocols, src: [...(protocols.src ?? []), "data"] },
    attributes: { ...attributes, source: (attributes.source ?? []).filter((name) => name !== "srcSet") },
  };
  return [raw, [plugin, narrowed], harden] as NonNullable<ComponentProps<typeof Streamdown>["rehypePlugins"]>;
})();

const urlTransform: NonNullable<ComponentProps<typeof Streamdown>["urlTransform"]> = (url, key, node) =>
  key === "src" && DATA_PICTURE.test(url) ? url : defaultUrlTransform(url, key, node);

/** One of the person's images MIZAN stored (Basar): served from the store, never forwarded. */
const STORED = /^\/api\/media\/[0-9a-f]{64}$/;

/** A path on MIZAN's own origin, as the browser would request it; null otherwise. */
function ownOrigin(src: string): URL | null {
  if (!src.startsWith("/")) return null;
  try {
    const url = new URL(src, window.location.origin);
    return url.origin === window.location.origin ? url : null;
  } catch {
    return null;
  }
}

/** True only for a stored image's exact path: no query, fragment, `..` or escapes. */
function stored(src: string): boolean {
  const url = ownOrigin(src);
  return url !== null && STORED.test(src) && url.pathname === src && !url.search && !url.hash;
}

/** Who would be asked for the picture: an http(s) address's host, or MIZAN's own. */
function pictureHost(src: string): string | null {
  const own = ownOrigin(src);
  if (own) return own.hostname || null;
  if (!/^https?:\/\/[^/\\\s?#@]/i.test(src)) return null;
  try {
    const url = new URL(src);
    return (url.protocol === "http:" || url.protocol === "https:") && url.hostname ? url.hostname : null;
  } catch {
    return null;
  }
}

/** True while the answer is still arriving: no remote picture loads then. */
const Streaming = createContext(false);

type PictureProps = ComponentProps<"img"> & { node?: unknown };

function Picture({ src, alt, width, height, title }: PictureProps) {
  const streaming = useContext(Streaming);
  const [shown, setShown] = useState(false);
  const address = typeof src === "string" ? src.trim() : "";
  const words = alt ?? "";

  if (DATA_PICTURE.test(address) || stored(address)) {
    return (
      <img src={address} alt={words} width={width} height={height} title={title} loading="lazy" className="max-w-full rounded-lg" />
    );
  }

  const host = pictureHost(address);
  if (!host) return words ? <span className="text-muted-foreground">{words}</span> : null;

  if (shown && !streaming) {
    return (
      <span className="inline-block min-h-10 max-w-full align-top">
        <img
          src={address}
          alt={words}
          width={width}
          height={height}
          title={title}
          referrerPolicy="no-referrer"
          decoding="async"
          className="max-w-full rounded-lg"
        />
      </span>
    );
  }

  return (
    <span className="my-1 inline-flex min-h-10 max-w-full flex-wrap items-center gap-2 rounded-lg border border-border bg-muted px-3 py-1.5 align-middle text-sm text-muted-foreground">
      <ImageIcon aria-hidden className="size-4 shrink-0" />
      <span className="min-w-0 break-words">
        Picture from <span className="font-medium text-foreground">{host}</span>
        {words ? <span>: {words}</span> : null}
      </span>
      <Button
        type="button"
        size="sm"
        variant="outline"
        disabled={streaming}
        aria-label={`Show picture from ${host}`}
        title={streaming ? "Shown once the answer is complete" : undefined}
        onClick={() => setShown(true)}
      >
        Show
      </Button>
    </span>
  );
}

interface MarkdownProps {
  content: string;
  /** Element overrides (e.g. `p` to make Arabic words tappable). */
  components?: Partial<Components>;
  /** True while the text is still arriving. */
  streaming?: boolean;
}

export const Markdown = memo(function Markdown({ content, components, streaming = false }: MarkdownProps) {
  const plugins = usePlugins(content);
  // The picture rule is placed last so no caller's override can skip it.
  const elements = useMemo(() => ({ ...components, img: Picture }), [components]);
  return (
    <div className="prose">
      <Streaming.Provider value={streaming}>
        <Streamdown
          mode={streaming ? "streaming" : "static"}
          isAnimating={streaming}
          parseIncompleteMarkdown={streaming}
          dir="auto"
          plugins={plugins}
          rehypePlugins={rehypePlugins}
          urlTransform={urlTransform}
          shikiTheme={["github-light", "github-dark"]}
          codeBlockMaxHeight={520}
          components={elements}
        >
          {content}
        </Streamdown>
      </Streaming.Provider>
    </div>
  );
});

export type { Components };
