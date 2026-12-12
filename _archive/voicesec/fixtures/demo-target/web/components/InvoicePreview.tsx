import { submitCheckout } from "../lib/api";

export async function triggerInvoiceCheckout(email: string, orderId: string) {
  return submitCheckout(email, orderId);
}

export function InvoicePreview({ noteHtml }: { noteHtml: string }) {
  return {
    dangerouslySetInnerHTML: { __html: noteHtml },
  };
}
