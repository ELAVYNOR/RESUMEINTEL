import type { HistoryItem } from "../services/dashboard";

export const LIBRARY_CHANGED = "resumes-changed";

export type ResumeCard = {
  key: string;
  id: string;
  variant: "resume" | "resume_photo";
  photo: boolean;
  title: string;
  created: string;
  profile: string;
  skills: string[];
  html: string | null;
  pdf: string;
};

/** One card per saved file: a generation can have a photo and a no-photo version. */
export function toCards(items: HistoryItem[]): ResumeCard[] {
  return items.flatMap((item) =>
    ([
      ["resume_photo", item.photo_html, item.photo_pdf],
      ["resume", item.html, item.pdf],
    ] as const).flatMap(([variant, html, pdf]) =>
      pdf
        ? [{
            key: `${item.id}-${variant}`,
            id: item.id,
            variant,
            photo: variant === "resume_photo",
            title: item.names?.[variant] ?? item.title,
            created: item.created,
            profile: item.profile_type
              ? item.profile_type === "experienced" ? "Experienced" : "Fresher"
              : "",
            skills: item.skills ?? [],
            html: html ?? null,
            pdf,
          }]
        : []
    )
  );
}
