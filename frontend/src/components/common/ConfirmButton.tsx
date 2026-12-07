import { useState, type ReactNode } from "react";
import { Button, type ButtonProps } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";

/** A button that asks for confirmation first (used for destructive or approval actions). */
export function ConfirmButton({ onConfirm, title, description, confirmLabel = "Confirm", children, loading, ...props }: ButtonProps & {
  onConfirm: () => void;
  title: string;
  description?: ReactNode;
  confirmLabel?: string;
}) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button {...props} loading={loading} onClick={() => setOpen(true)}>
        {children}
      </Button>
      <Dialog
        open={open}
        onClose={() => setOpen(false)}
        title={title}
        description={description}
        footer={
          <>
            <Button variant="outline" onClick={() => setOpen(false)}>Cancel</Button>
            <Button
              variant={props.variant === "destructive" ? "destructive" : "default"}
              onClick={() => {
                setOpen(false);
                onConfirm();
              }}
            >
              {confirmLabel}
            </Button>
          </>
        }
      >
        <p className="text-sm text-muted-foreground">This action is recorded in the audit log.</p>
      </Dialog>
    </>
  );
}
