/**
 * QuantiVisionMark — Official QuantiVision logo image for Navbar & BootScreen
 */

export const QuantiVisionMark = ({ size = 28 }) => (
    <img
        src="/logo.png"
        alt="QuantiVision"
        width={size}
        height={size}
        className="shrink-0 rounded-md object-cover"
        style={{
            width: `${size}px`,
            height: `${size}px`,
            border: '1px solid var(--border-default)',
        }}
    />
);
