import React, { useState } from 'react';
import { IconEye, IconEyeOff } from './icons.jsx';

// Input shell with a leading icon. The hover / focus "pop" effect lives on this wrapper.
export function Field({ icon: Icon, area = false, children }) {
  return (
    <div className={`field${area ? ' field-area' : ''}`}>
      <Icon className="f-icon" />
      {children}
    </div>
  );
}

export function PasswordField({ icon, value, onChange, placeholder, autoComplete, label, ...props }) {
  const [show, setShow] = useState(false);
  return (
    <Field icon={icon}>
      <input required maxLength={64} {...props} className="has-eye" type={show ? 'text' : 'password'} value={value} onChange={onChange}
        placeholder={placeholder} autoComplete={autoComplete} aria-label={label} />
      <button type="button" className="eye" aria-label={show ? 'Hide password' : 'Show password'} aria-pressed={show} onClick={() => setShow(s => !s)}>
        {show ? <IconEyeOff /> : <IconEye />}
      </button>
    </Field>
  );
}
