# Dépendances hors ligne pour l'image Docker

Ce dossier sert uniquement au build local lorsque TLS est intercepté.
Les wheels Linux et `libgomp1.deb` ne vont pas dans Git.
En CI, le dossier peut ne contenir que `wheels/.gitkeep` : l'image installe alors les paquets depuis PyPI et `libgomp1` depuis Debian.
