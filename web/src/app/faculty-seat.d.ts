declare module "*/autograde/instructor_seat.js" {
  export function watchFacultySeat(scope: string, csrf: string, seconds: number,
      forget: (curtain: HTMLDialogElement) => void): {finish(): void; dispose(): void};
}
