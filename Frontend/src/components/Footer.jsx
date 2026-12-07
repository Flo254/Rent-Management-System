export default function Footer() {
  return (
    <footer className="site-footer" id="contact">
      <div className="footer-logo">
        <span className="brand-mark" aria-hidden="true">⌂</span>
        <span className="footer-logo-text">Rent Management<strong>System</strong></span>
      </div>
      <div className="site-footer-contact">
        <a href="tel:+254742964267"><span aria-hidden="true">☎</span> +254 742964267</a>
        <a href="mailto:florencemwita94@gmail.com"><span aria-hidden="true">✉</span> florencemwita94@gmail.com</a>
      </div>
      <p className="footer-copyright">© {new Date().getFullYear()} Rent Management System. All rights reserved.</p>
      <a
        className="whatsapp-float"
        href="https://wa.me/254742964267?text=Hello%20Rent%20Management%20System"
        target="_blank"
        rel="noreferrer"
        title="+254 742964267"
        aria-label="Contact us on WhatsApp at +254 742964267"
      >
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <path d="M12 2.2a9.7 9.7 0 0 0-8.3 14.7L2.4 22l5.2-1.3A9.8 9.8 0 1 0 12 2.2Zm0 17.7a7.8 7.8 0 0 1-4-1.1l-.3-.2-3.1.8.8-3-.2-.3A7.8 7.8 0 1 1 12 19.9Zm4.3-5.8c-.2-.1-1.4-.7-1.7-.8-.2-.1-.4-.1-.5.1l-.8.9c-.1.2-.3.2-.5.1a6.4 6.4 0 0 1-3.2-2.8c-.2-.3.2-.4.7-1.2.1-.2 0-.3 0-.5l-.8-1.9c-.2-.5-.4-.4-.6-.4h-.5c-.2 0-.5.1-.7.3-.3.3-.9.9-.9 2.1s.9 2.4 1 2.6c.1.2 1.8 2.8 4.3 3.8 1.6.7 2.2.7 3 .6.5-.1 1.4-.6 1.6-1.1.2-.5.2-1 .1-1.1-.1-.2-.3-.3-.5-.4Z" />
        </svg>
      </a>
    </footer>
  )
}
