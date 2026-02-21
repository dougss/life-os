import Link from "next/link";

export default function NotFound() {
  return (
    <div className="flex h-screen flex-col items-center justify-center gap-4">
      <h2 className="text-2xl font-semibold">Pagina nao encontrada</h2>
      <Link href="/" className="text-primary underline">
        Voltar ao inicio
      </Link>
    </div>
  );
}
