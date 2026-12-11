const CUSTOM_LOGO_SRC: string | null = null;

export function BrandLogo({ onClick }: { onClick: () => void }) {
  return (
    <button
      type="button"
      className="brand-logo"
      onClick={onClick}
      aria-label="CodeBoost home"
    >
      <span className="brand-logo__frame" aria-hidden="true">
        {CUSTOM_LOGO_SRC ? (
          <img src={CUSTOM_LOGO_SRC} alt="" />
        ) : (
          <svg viewBox="0 0 44 44" role="img">
            <path className="logo-bracket" d="M15 10H9v24h6" />
            <path className="logo-bracket" d="M29 10h6v24h-6" />
            <path className="logo-pulse" d="M14 23h5l3-8 5 15 3-7h4" />
          </svg>
        )}
      </span>
      <span>CodeBoost</span>
    </button>
  );
}
