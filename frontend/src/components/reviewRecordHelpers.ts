import type { ReviewRecord } from "../types";

type SourceData = ReviewRecord["source_data"];

export type SourceObject = Record<string, unknown>;

export function toSourceObject(sourceData: SourceData): SourceObject {
  if (typeof sourceData === "string") {
    try {
      const parsed = JSON.parse(sourceData);
      if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
        return parsed as SourceObject;
      }
    } catch {
      return { raw: sourceData };
    }
  }
  if (sourceData && typeof sourceData === "object") {
    return sourceData as SourceObject;
  }
  return {};
}

export function getReviewDisplayLabel(record: ReviewRecord): string {
  if (typeof record.display_label === "string" && record.display_label.trim()) {
    return record.display_label.trim();
  }

  const source = toSourceObject(record.source_data);
  if (source["display_label"] && typeof source["display_label"] === "string") {
    return String(source["display_label"]).trim();
  }
  if (source["row_label"] && typeof source["row_label"] === "string") {
    return String(source["row_label"]).trim();
  }
  if (source["Clause/Ref"] && typeof source["Clause/Ref"] === "string") {
    return String(source["Clause/Ref"]).trim();
  }

  return `Row ${record.row_index}`;
}

export function getReviewSummaryLine(record: ReviewRecord): string {
  const source = toSourceObject(record.source_data);
  const firstEntry = Object.entries(source)[0];
  if (!firstEntry) {
    return "";
  }
  return `${firstEntry[0]}: ${firstEntry[1]}`;
}
