import { useState } from 'react';
import { Eye, EyeOff, LockKeyhole } from 'lucide-react';
import { errorText, fieldLabel, inputShell, textInput } from './authStyles';
interface Props {
  id: string; label: string; value: string; onChange: (value: string) => void;
  autoComplete?: 'current-password' | 'new-password'; minLength?: number; describedBy?: string; error?: string;
}
export default function PasswordField({ id, label, value, onChange, autoComplete = 'new-password', minLength, describedBy, error }: Props) {
  const [visible, setVisible] = useState(false);
  const description = [describedBy, error ? id + '-error' : ''].filter(Boolean).join(' ') || undefined;
  return <div>
    <label htmlFor={id} className={fieldLabel}>{label}</label>
    <div className={inputShell}><LockKeyhole size={18} className="shrink-0 text-[#8c8f91]" />
      <input id={id} name={id} className={textInput} type={visible ? 'text' : 'password'} autoComplete={autoComplete} placeholder={label} required minLength={minLength} aria-invalid={!!error} aria-describedby={description} value={value} onChange={event => onChange(event.target.value)} />
      <button type="button" className="rounded-md p-2 text-[#6d747b] hover:bg-[#eee8e1]" aria-label={`${visible ? 'Ẩn' : 'Hiện'} ${label.toLocaleLowerCase()}`} aria-pressed={visible} onClick={() => setVisible(!visible)}>{visible ? <EyeOff size={18} /> : <Eye size={18} />}</button>
    </div>
    {error && <p id={id + '-error'} className={errorText} role="alert">{error}</p>}
  </div>;
}
