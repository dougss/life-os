"use client";

export default function GlobalError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <html lang="pt-BR" className="dark">
      <body>
        <div
          style={{
            display: "flex",
            flexDirection: "column",
            alignItems: "center",
            justifyContent: "center",
            height: "100vh",
            gap: "1rem",
          }}
        >
          <h2>Algo deu errado</h2>
          <p>{error.message}</p>
          <button type="button" onClick={reset}>
            Tentar novamente
          </button>
        </div>
      </body>
    </html>
  );
}
