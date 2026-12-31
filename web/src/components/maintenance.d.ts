declare module "*/autograde/maintenance_notice.js" {
  export function watchMaintenance(options: {
    audience: "instructor" | "student";
    publish: (notice: {heading: string; message: string; urgent: boolean} | null) => void;
  }): () => void;
}
