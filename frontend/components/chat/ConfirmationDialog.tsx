"use client";

import { AlertTriangleIcon, CheckIcon, XIcon } from "lucide-react";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { useInterruptStore } from "@/store/interrupt";

const TOOL_DISPLAY_NAMES: Record<string, string> = {
  create_goal: "Criar Meta",
  create_reflection: "Registrar Reflexao",
  log_transaction: "Registrar Transacao",
  update_holding: "Atualizar Investimento",
  create_financial_goal: "Criar Meta Financeira",
  create_diet_plan: "Criar Plano de Dieta",
};

function formatArgs(args: Record<string, unknown>): string {
  return Object.entries(args)
    .filter(([, v]) => v != null)
    .map(([k, v]) => `${k}: ${typeof v === "object" ? JSON.stringify(v) : String(v)}`)
    .join("\n");
}

export function ConfirmationDialog() {
  const { pending, resolve, clear } = useInterruptStore();

  if (!pending) return null;

  const displayName =
    TOOL_DISPLAY_NAMES[pending.toolName] || pending.toolName;
  const formattedArgs = formatArgs(pending.toolArgs);

  const handleApprove = () => {
    resolve?.({ decision: "approve" });
    clear();
  };

  const handleReject = () => {
    resolve?.({ decision: "reject" });
    clear();
  };

  return (
    <Dialog open onOpenChange={(open) => !open && handleReject()}>
      <DialogContent showCloseButton={false}>
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <AlertTriangleIcon className="size-5 text-amber-500" />
            Confirmar acao
          </DialogTitle>
          <DialogDescription>
            {pending.description ||
              `O agente quer executar: ${displayName}`}
          </DialogDescription>
        </DialogHeader>

        <div className="rounded-md border bg-muted/50 p-3">
          <p className="mb-1 text-xs font-medium text-muted-foreground">
            {displayName}
          </p>
          {formattedArgs && (
            <pre className="whitespace-pre-wrap text-sm">{formattedArgs}</pre>
          )}
        </div>

        <DialogFooter>
          <Button variant="outline" onClick={handleReject}>
            <XIcon className="mr-1 size-4" />
            Cancelar
          </Button>
          <Button onClick={handleApprove}>
            <CheckIcon className="mr-1 size-4" />
            Aprovar
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
