import { type RefObject, useEffect, useRef } from "react";

/**
 * A ref for a box that is a tab stop only while it is longer or wider than it shows, so
 * a keyboard can scroll it (axe scrollable-region-focusable); one that fits adds no stop.
 * Set on the element, as Base UI's ScrollArea does for its viewport, and measured again
 * whenever the box resizes or `content` changes. (ScrollArea itself is not used for these
 * boxes: it hides the native scrollbars and draws only a vertical one, while a diff or a
 * command scrolls sideways.)
 */
export function useScrollStop<T extends HTMLElement>(content: unknown): RefObject<T | null> {
  const box = useRef<T>(null);
  useEffect(() => {
    const element = box.current;
    if (!element) return;
    const measure = () => {
      const scrolls = element.scrollHeight > element.clientHeight || element.scrollWidth > element.clientWidth;
      if (scrolls) element.tabIndex = 0;
      else element.removeAttribute("tabindex");
    };
    measure();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, [content]);
  return box;
}
