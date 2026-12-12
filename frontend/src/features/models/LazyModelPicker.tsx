/**
 * The model picker, loaded when the menu holding it first opens (the composer's
 * "+"), so the chat page does not carry it.
 */
import { lazy, Suspense } from "react";
import type { ModelPickerProps } from "./ModelPicker";

const ModelPicker = lazy(() => import("./ModelPicker"));

export function LazyModelPicker(props: ModelPickerProps) {
  return (
    <Suspense fallback={<output className="block text-xs text-muted-foreground">Loading the models…</output>}>
      <ModelPicker {...props} />
    </Suspense>
  );
}
