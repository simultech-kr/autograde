import {useEffect, useRef, useState, type FormEvent} from "react";
import s from "./student.module.css";

export function PasswordChangeForm({courseLogin, busy, change}: {
  courseLogin: boolean; busy: boolean; change: (fields: Record<string, string>) => Promise<string | undefined>;
}) {
  const current = useRef<HTMLInputElement>(null);
  const [error, setError] = useState("");
  useEffect(() => { if (error) current.current?.focus(); }, [error]);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || !current.current) return;
    const form = event.currentTarget;
    const fields = new FormData(form);
    current.current.value = "";
    setError("");
    const message = await change({
      current_password: String(fields.get("current_password")), new_password: String(fields.get("new_password")),
      confirm_password: String(fields.get("confirm_password")),
    });
    if (message && form.isConnected) setError(message);
  }
  return <form onSubmit={submit}>
    <label>{courseLogin ? "현재 수업 비밀번호" : "현재 회원 비밀번호"}
      <input ref={current} name="current_password" type="password" autoComplete="off" minLength={courseLogin ? 6 : 8}
        maxLength={128} required aria-invalid={error ? true : undefined} aria-describedby={error ? "current-password-error" : undefined}
        onChange={() => setError("")} /></label>
    {error && <p id="current-password-error" role="alert" className={s.error}>{error}</p>}
    <label>새 회원 비밀번호<input name="new_password" type="password" autoComplete="off" minLength={8} maxLength={128} required /></label>
    <label>새 회원 비밀번호 확인<input name="confirm_password" type="password" autoComplete="off" minLength={8} maxLength={128} required /></label>
    <p className={s.muted}>변경하면 기존 웹 로그인·수령 코드·IDE 인증이 종료됩니다. 새 비밀번호로 로그인하고 새 수령 코드로 IDE를 연결하세요. 제출한 코드와 점수는 유지됩니다.</p>
    <button className={s.primary} disabled={busy}>{courseLogin ? "개인 비밀번호 설정" : "비밀번호 변경"}</button>
  </form>;
}
