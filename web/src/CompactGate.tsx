import { useEffect, useRef, useState, type FormEvent } from "react";
import { login, type SessionUser } from "./api";
import "./compact.css";

type PrintPhase = "idle" | "scanning" | "success";

const DEMO_ANALYST = "analyste-demo";
const DEMO_CODE = "aml-demo";

const INTRO = [
  {
    kicker: "01 / 03",
    title: "Vos alertes",
    accent: "En un seul endroit",
    text: "La cellule voit d'abord les virements à revoir, dans la limite de K = 300 par jour.",
    art: "/intro/wallet-match.png",
  },
  {
    kicker: "02 / 03",
    title: "Chaque signal",
    accent: "À sa place",
    text: "Le score, les motifs et le voisinage restent lisibles avant toute décision.",
    art: "/intro/jar-match.png",
  },
  {
    kicker: "03 / 03",
    title: "Revue humaine",
    accent: "Par défaut",
    text: "Aucune décision n'est automatique. L'analyste lit l'alerte, puis tranche.",
    art: "/intro/shield-match.png",
  },
];

function readFlag(key: string): boolean {
  try {
    return localStorage.getItem(key) === "1";
  } catch {
    return false;
  }
}

function writeValue(key: string, value: string) {
  try {
    localStorage.setItem(key, value);
  } catch {
    /* Le drapeau reste en mémoire si le stockage est indisponible. */
  }
}

function FingerprintIcon({ size = 32 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M12 10a2 2 0 0 0-2 2c0 1.02-.1 2.51-.26 4" />
      <path d="M14 13.12c0 2.38 0 6.38-1 8.88" />
      <path d="M17.29 21.02c.12-.6.43-2.3.5-3.02" />
      <path d="M2 12a10 10 0 0 1 18-6" />
      <path d="M2 16h.01" />
      <path d="M21.8 16c.2-2 .131-5.354 0-6" />
      <path d="M5 19.5C5.5 18 6 15 6 12a6 6 0 0 1 .34-2" />
      <path d="M8.65 22c.21-.66.45-1.32.57-2" />
      <path d="M9 6.8a6 6 0 0 1 9 5.2v2" />
    </svg>
  );
}

export function clearCompactSession() {
  try {
    localStorage.removeItem("aml-analyst");
    localStorage.removeItem("aml-compact-intro");
  } catch {
    /* La session reste en mémoire si le stockage est indisponible. */
  }
}

export function CompactGate({
  onEnter,
  showIntro = true,
}: {
  onEnter: (session: SessionUser) => void;
  showIntro?: boolean;
}) {
  const [introDone, setIntroDone] = useState(() => !showIntro || readFlag("aml-compact-intro"));
  const [introStep, setIntroStep] = useState(0);
  const [analyst, setAnalyst] = useState(DEMO_ANALYST);
  const [code, setCode] = useState(DEMO_CODE);
  const [showCode, setShowCode] = useState(false);
  const [notice, setNotice] = useState("");
  const [printOpen, setPrintOpen] = useState(false);
  const [printPhase, setPrintPhase] = useState<PrintPhase>("idle");
  const [printHint, setPrintHint] = useState("Touchez le capteur");
  const scanTimer = useRef<number | null>(null);

  const demoFilled = analyst === DEMO_ANALYST && code === DEMO_CODE;

  function finishIntro() {
    writeValue("aml-compact-intro", "1");
    setIntroDone(true);
  }

  function reopenIntro() {
    try {
      localStorage.removeItem("aml-compact-intro");
    } catch {
      /* L'introduction reste réouvrable en mémoire si le stockage est indisponible. */
    }
    setIntroStep(0);
    setNotice("");
    setIntroDone(false);
  }

  function clearDemo() {
    setAnalyst("");
    setCode("");
    setNotice("");
  }

  function credentialsReady(): boolean {
    if (!analyst.trim()) {
      setNotice("L'identifiant est obligatoire.");
      return false;
    }
    if (code.trim().length < 8) {
      setNotice("Le mot de passe doit contenir au moins 8 caractères.");
      return false;
    }
    return true;
  }

  function stopScan() {
    if (scanTimer.current !== null) {
      window.clearTimeout(scanTimer.current);
      scanTimer.current = null;
    }
  }

  function closePrint() {
    stopScan();
    setPrintOpen(false);
    setPrintPhase("idle");
    setPrintHint("Touchez le capteur");
  }

  function openPrint() {
    if (!credentialsReady()) return;
    setNotice("");
    setPrintPhase("idle");
    setPrintHint("Touchez le capteur");
    setPrintOpen(true);
  }

  async function submitLogin() {
    if (!credentialsReady()) return;
    try {
      const session = await login(analyst.trim(), code);
      writeValue("aml-analyst", session.username);
      onEnter(session);
    } catch (error) {
      closePrint();
      setNotice(error instanceof Error ? error.message : "Connexion refusée.");
    }
  }

  function startScan() {
    if (printPhase === "scanning" || printPhase === "success") return;
    stopScan();
    setPrintPhase("scanning");
    setPrintHint("Lecture de l'empreinte…");
    scanTimer.current = window.setTimeout(() => {
      setPrintPhase("success");
      setPrintHint("Empreinte reconnue");
      scanTimer.current = window.setTimeout(() => {
        void submitLogin();
      }, 650);
    }, 1400);
  }

  useEffect(() => {
    if (!printOpen) return;
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") closePrint();
    }
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      stopScan();
    };
  }, [printOpen]);

  async function enterConsole(event: FormEvent) {
    event.preventDefault();
    await submitLogin();
  }

  if (!introDone) {
    const slide = INTRO[introStep];
    return (
      <div className="compact-root">
        <section className="cx-intro">
          <div className="cx-intro-top">
            <span>{slide.kicker}</span>
            <div className="cx-intro-bar" aria-hidden="true">
              <i style={{ width: `${((introStep + 1) / INTRO.length) * 100}%` }} />
            </div>
            <button type="button" onClick={finishIntro}>
              Passer
            </button>
          </div>
          <h1>
            {slide.title}
            <em>{slide.accent}</em>
          </h1>
          <p>{slide.text}</p>
          <div className="cx-intro-art" aria-hidden="true">
            <img src={slide.art} alt="" />
          </div>
          <button
            className="cx-intro-next"
            type="button"
            onClick={() => {
              if (introStep + 1 >= INTRO.length) finishIntro();
              else setIntroStep((value) => value + 1);
            }}
          >
            {introStep + 1 >= INTRO.length ? "Entrer" : "Suivant"}
          </button>
        </section>
      </div>
    );
  }

  return (
    <div className="compact-root">
      <section className="cx-entry">
        <div className="cx-entry-hero">
          <button className="cx-entry-back" type="button" onClick={reopenIntro} aria-label="Retour aux pages d'introduction">
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M15 18 9 12l6-6" />
            </svg>
          </button>
          <img className="cx-mark" src="/login-mark.png" alt="" />
          <h1>Bon retour</h1>
          <p>Connectez-vous pour ouvrir la console.</p>
        </div>
        <form className="cx-entry-card" onSubmit={enterConsole}>
          {demoFilled ? (
            <div className="cx-demo">
              <span className="cx-demo-check" aria-hidden="true">
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M20 6 9 17l-5-5" />
                </svg>
              </span>
              <p>Connexion démo préremplie.</p>
              <button type="button" onClick={clearDemo}>
                Effacer
              </button>
            </div>
          ) : null}
          <label className="cx-field">
            Identifiant
            <span className="cx-field-box">
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <path d="M20 21a8 8 0 0 0-16 0" />
                <circle cx="12" cy="8" r="4" />
              </svg>
              <input
                value={analyst}
                onChange={(event) => {
                  setAnalyst(event.target.value);
                  setNotice("");
                }}
                autoComplete="username"
                placeholder="analyste-demo"
              />
            </span>
          </label>
          <label className="cx-field">
            Code d'accès
            <span className="cx-field-box">
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <rect x="5" y="11" width="14" height="10" rx="2" />
                <path d="M8 11V8a4 4 0 0 1 8 0v3" />
              </svg>
              <input
                type={showCode ? "text" : "password"}
                value={code}
                onChange={(event) => {
                  setCode(event.target.value);
                  setNotice("");
                }}
                autoComplete="current-password"
                placeholder="Au moins 8 caractères"
              />
              <button
                className="cx-eye"
                type="button"
                onClick={() => setShowCode((value) => !value)}
                aria-label={showCode ? "Masquer le code" : "Afficher le code"}
              >
                {showCode ? (
                  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                    <path d="M3 3l18 18" />
                    <path d="M10.6 10.6A3 3 0 0 0 12 15a3 3 0 0 0 2.4-4.4" />
                    <path d="M9.9 5.1A10.8 10.8 0 0 1 12 5c7 0 10 7 10 7a18.4 18.4 0 0 1-3.2 4.4" />
                    <path d="M6.1 6.1C3.8 7.8 2 12 2 12s3 7 10 7a10.4 10.4 0 0 0 4.2-.9" />
                  </svg>
                ) : (
                  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                    <path d="M2 12s3-7 10-7 10 7 10 7-3 7-10 7S2 12 2 12z" />
                    <circle cx="12" cy="12" r="3" />
                  </svg>
                )}
              </button>
            </span>
          </label>
          {notice ? <p className="cx-note">{notice}</p> : null}
          <div className="cx-entry-actions">
            <button className="cx-primary" type="submit">
              Entrer
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <path d="M5 12h14" />
                <path d="m13 6 6 6-6 6" />
              </svg>
            </button>
            <button
              className="cx-print"
              type="button"
              onClick={(event) => {
                openPrint();
                event.currentTarget.blur();
              }}
              onContextMenu={(event) => event.preventDefault()}
              aria-label="Connexion par empreinte digitale"
            >
              <FingerprintIcon />
            </button>
          </div>
          <p className="cx-entry-safe">
            <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M12 3 4 7v5c0 5 3.5 8 8 9 4.5-1 8-4 8-9V7z" />
            </svg>
            Aucune décision n'est prise à votre place
          </p>
        </form>
      </section>
      {printOpen ? (
        <div className="cx-bio" role="dialog" aria-modal="true" aria-labelledby="cx-bio-title">
          <div className="cx-bio-sheet">
            <p className="cx-bio-app">AML Intelligence</p>
            <h2 id="cx-bio-title">Vérification de l'empreinte</h2>
            <p className="cx-bio-text">Placez votre doigt sur le capteur pour confirmer votre identité.</p>
            <button
              className={`cx-bio-sensor is-${printPhase}`}
              type="button"
              onClick={(event) => {
                startScan();
                event.currentTarget.blur();
              }}
              onContextMenu={(event) => event.preventDefault()}
              aria-label="Capteur d'empreinte digitale"
            >
              <span className="cx-bio-ring" aria-hidden="true" />
              <span className="cx-bio-core">
                {printPhase === "success" ? (
                  <svg width="42" height="42" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                    <path d="M20 6 9 17l-5-5" />
                  </svg>
                ) : (
                  <FingerprintIcon size={54} />
                )}
              </span>
            </button>
            <p className="cx-bio-hint">{printHint}</p>
            <button className="cx-bio-cancel" type="button" onClick={closePrint}>
              Annuler
            </button>
          </div>
        </div>
      ) : null}
    </div>
  );
}
