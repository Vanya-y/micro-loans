import React, { useEffect, useRef } from 'react';
import exchangeVideo from '../assets/money-exchange.mp4';
import exchangePoster from '../assets/money-exchange-poster.jpg';
import { IconShield, IconLayers, IconChart } from './icons.jsx';

// Full-screen background video. The clip itself is already cross-faded at the
// loop point, so it repeats without a visible jump. Fades in once it can play.
function ExchangeVideo() {
  const ref = useRef(null);
  useEffect(() => {
    const v = ref.current;
    if (!v) return;
    const play = () => { const p = v.play(); if (p && p.catch) p.catch(() => {}); };
    const onReady = () => v.classList.add('ready');
    const onPause = () => { if (!document.hidden) play(); };
    const onVisible = () => { if (!document.hidden) play(); };
    v.addEventListener('canplay', onReady);
    v.addEventListener('pause', onPause);
    document.addEventListener('visibilitychange', onVisible);
    if (v.readyState >= 3) onReady();
    play();
    return () => {
      v.removeEventListener('canplay', onReady);
      v.removeEventListener('pause', onPause);
      document.removeEventListener('visibilitychange', onVisible);
    };
  }, []);
  return (
    <div className="login-bg" aria-hidden="true">
      <video ref={ref} className="login-bg-video" src={exchangeVideo} poster={exchangePoster} autoPlay muted loop playsInline preload="auto" tabIndex={-1} disablePictureInPicture controlsList="nodownload noplaybackrate nofullscreen" />
      <div className="login-bg-tags">
        <span className="tag tag-lender"><i />Lender</span>
        <span className="tag-arrow"><i /><i /><i /></span>
        <span className="tag tag-user"><i />Borrower</span>
      </div>
    </div>
  );
}

const features = [
  { Icon: IconShield, title: 'Verified Profiles', text: 'Signed demo credentials' },
  { Icon: IconLayers, title: 'Smart Lending', text: 'AI-based risk evaluation' },
  { Icon: IconChart, title: 'Track & Manage', text: 'Loans and repayments' },
];

// Shared frame for the Login and Register pages: video, navbar, hero (left), card (right), footer.
export default function AuthShell({ topAction, children }) {
  const dialog = useRef(null)
  const [topic,setTopic] = React.useState('')
  const info = {
    Features:'Register, verify a demo identity and apply for credit. Review model estimates, sign agreements and verify document hashes and ledger events.',
    About:'Credence is a learning environment. Use synthetic financial data and sample agreements only. All transfers are simulated.',
    Contact:'For setup codes or account support, contact the administrator running this local installation. Never share your password, authenticator key or recovery codes.'
  }
  return (
    <div className="login-page">
      <dialog ref={dialog}><h2>{topic}</h2><p>{info[topic]}</p><button className="primary" onClick={()=>dialog.current.close()}>Close</button></dialog>
      <ExchangeVideo />
      <header className="login-top">
        <a className="login-brand" href="#/login" aria-label="Credence home">
          <div className="brand-mark">C</div>
          <div><b>Credence</b><small>INTELLIGENT LENDING</small></div>
        </a>
        <nav className="auth-nav" aria-label="Main">
          <a href="#/login" data-label="Home">Home</a>
          {Object.keys(info).map(title=><a href="#help" key={title} data-label={title} onClick={e=>{e.preventDefault();setTopic(title);dialog.current.showModal()}}>{title}</a>)}
        </nav>
        <div className="login-top-actions">{topAction}</div>
      </header>
      <main className="login-split">
        <div className="auth-grid">
          <section className="auth-hero">
            <h1 className="login-title">Lending Built on <em>Trust &amp; Transparency</em></h1>
            <span className="title-rule" aria-hidden="true" />
            <p className="login-intro">A secure and intelligent platform for borrowers and lenders.</p>
            <ul className="auth-features">
              {features.map(({ Icon, title, text }) => (
                <li key={title}>
                  <span className="feat-icon"><Icon /></span>
                  <span><b>{title}</b><small>{text}</small></span>
                </li>
              ))}
            </ul>
          </section>
          <div className="auth-card-wrap">{children}</div>
        </div>
      </main>
      <p className="login-footer">Credence · Intelligent lending</p>
    </div>
  );
}
