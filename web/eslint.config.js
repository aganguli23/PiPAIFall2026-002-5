// Lint the web app: JS recommended rules, React (JSX) and the hooks rules, which catch missing effect dependencies.
import js from "@eslint/js";
import globals from "globals";
import react from "eslint-plugin-react";
import hooks from "eslint-plugin-react-hooks";

export default [
  { ignores: ["dist/**"] },
  js.configs.recommended,
  {
    files: ["**/*.{js,jsx}"],
    languageOptions: {
      ecmaVersion: "latest",
      sourceType: "module",
      globals: { ...globals.browser },
      parserOptions: { ecmaFeatures: { jsx: true } },
    },
    settings: { react: { version: "detect" } },
    plugins: { react, "react-hooks": hooks },
    rules: {
      ...react.configs.recommended.rules,
      ...react.configs["jsx-runtime"].rules,
      ...hooks.configs.recommended.rules,
      "react/prop-types": "off",
      "react/no-unescaped-entities": "off",   // apostrophes and quotes in copy render fine in React
    },
  },
  { files: ["*.config.js", "test/**"], languageOptions: { globals: { ...globals.node } } },
  { files: ["public/voice/**"], languageOptions: { globals: { ...globals.audioWorklet } } },
];
