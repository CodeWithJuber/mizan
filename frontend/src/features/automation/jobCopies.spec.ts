import { describe, expect, it } from "vitest";
import { copiesDeletedToast, oldCopies } from "./jobCopies";

const copy = (id: string) => ({ id, name: `App (job ${id})`, created_at: null });

describe("oldCopies", () => {
  it("lists every copy but the one kept", () => {
    expect(oldCopies({ copies: [copy("c"), copy("b"), copy("a")], kept: "c" }).map((c) => c.id))
      .toEqual(["b", "a"]);
  });

  it("is empty when only the newest is left, or none at all", () => {
    expect(oldCopies({ copies: [copy("c")], kept: "c" })).toEqual([]);
    expect(oldCopies({ copies: [], kept: null })).toEqual([]);
  });
});

describe("copiesDeletedToast", () => {
  it("names how many went and that the newest stays", () => {
    expect(copiesDeletedToast({ deleted: ["a", "b"], kept: "c", busy: [], failed: [] })).toEqual({
      type: "success",
      title: "Deleted 2 old copies",
      description: "The newest copy is kept.",
    });
  });

  it("says one copy in the singular", () => {
    expect(copiesDeletedToast({ deleted: ["a"], kept: "c", busy: [], failed: [] }).title)
      .toBe("Deleted 1 old copy");
  });

  it("says why a copy a run works in was left", () => {
    const toast = copiesDeletedToast({ deleted: ["a"], kept: "c", busy: ["b"], failed: [] });
    expect(toast.type).toBe("warning");
    expect(toast.description).toContain("1 copy is in use by a run and was left. Try again once it ends.");
  });

  it("reports copies that could not be deleted as an error with a next step", () => {
    const toast = copiesDeletedToast({ deleted: [], kept: "c", busy: [], failed: ["a", "b"] });
    expect(toast.type).toBe("error");
    expect(toast.title).toBe("2 copies could not be deleted");
    expect(toast.description).toContain("Try again, or delete them from Code → Projects.");
  });

  it("says plainly when there was nothing to delete", () => {
    expect(copiesDeletedToast({ deleted: [], kept: "c", busy: [], failed: [] })).toEqual({
      type: "info",
      title: "Nothing to delete",
      description: "Only the newest copy is left.",
    });
  });
});
