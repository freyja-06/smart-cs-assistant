import { useState } from 'react';
import { Eye, EyeOff, LockKeyhole } from 'lucide-react';

interface Props {
  id: string;
  label: string;
  value: string;
  onChange: (value: string) => void;
  autoComplete?: 'current-password' | 'new-password';
  minLength?: number;
  describedBy?: string;
}
export default function PasswordField({ id, label, value, onChange, autoComplete = 'new-password', minLength, describedBy }: Props) {
  const [visible, setVisible] = useState(false);
  return <>
    <label htmlFor={id}>{label}</label>
    <div className="input-wrap">
      <LockKeyhole size={18} />
      <input id={id} name={id} type={visible ? 'text' : 'password'} autoComplete={autoComplete} placeholder={label} required minLength={minLength} aria-describedby={describedBy} value={value} onChange={event => onChange(event.target.value)} />
      <button type="button" className="icon-button" aria-label={`${visible ? 'Ẩn' : 'Hiện'} ${label.toLocaleLowerCase()}`} aria-pressed={visible} onClick={() => setVisible(!visible)}>{visible ? <EyeOff size={18} /> : <Eye size={18} />}</button>
    </div>
  </>;
}
