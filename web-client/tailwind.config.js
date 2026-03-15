var config = {
    content: ["./index.html", "./src/**/*.{ts,tsx}"],
    theme: {
        extend: {
            colors: {
                warmbg: "#F7F3EC",
                warmpanel: "#FAF7F2",
                warmink: "#3D3934",
                warmmuted: "#6E675E",
                sage: "#6C8A7A",
                dustyblue: "#6F8CA8",
                coralsoft: "#C56B60",
                orangesoft: "#D68A58",
            },
            fontFamily: {
                sans: ["Noto Sans TC", "Plus Jakarta Sans", "Segoe UI", "sans-serif"],
            },
            boxShadow: {
                warm: "0 10px 30px rgba(60,40,20,0.08)",
            },
        },
    },
    plugins: [],
};
export default config;
