# BRVM Analytics V3

Application statique HTML/CSS/JavaScript compatible avec GitHub Pages, sans dépendance externe.

## Installation
1. Décompresser l'archive.
2. Copier **tous** les fichiers à la racine du dépôt GitHub Pages (ou dans le dossier publié).
3. Activer GitHub Pages dans Settings > Pages. La page `index.html` est le point d'entrée.
4. Pour un essai local, lancer un serveur HTTP depuis ce dossier, par exemple `python3 -m http.server 8000`, puis ouvrir `http://localhost:8000`. L'ouverture directe en `file://` peut bloquer les chargements JSON.
5. Après déploiement, recharger la page. Si l'ancienne version persiste, vider les données du site ou désinscrire l'ancien service worker.

## Données
- `data.json` : fichier fourni par l'utilisateur, **non vérifié**, 48 titres, cours, volumes, RSI, PER et rendement. Les 10 points `history` non datés ne sont volontairement pas utilisés pour calculer les indicateurs.
- `history.json` : ajouter les clôtures datées et vérifiées. Format :
```json
{"schema_version":1,"stocks":{"SGBC":[{"date":"2026-01-02","close":10000,"volume":1500}]}}
```
L'exemple ci-dessus décrit uniquement le **format**, pas un cours réel. Prévoir au moins 200 séances pour la MM200. Le graphique, les MM, le RSI, le MACD, les Bollinger et les volumes s'activent après chargement de ces données.
- `fundamentals.json` : ajouter les données annuelles vérifiées, au plus cinq exercices affichés. Format :
```json
{"schema_version":1,"stocks":{"SGBC":[{"year":2025,"revenue":null,"net_income":null,"equity":null,"eps":null,"dividend":null,"roe":null,"pb":null,"net_margin":null,"payout":null,"source":"Rapport annuel officiel à renseigner"}]}}
```
Les exemples ne contiennent volontairement **aucune valeur financière inventée**. Montants `revenue`, `net_income`, `equity` en millions de FCFA; `eps`, `dividend` en FCFA par action; `roe`, `net_margin`, `payout` en pourcentage; `pb` sans unité. Pour les banques, `revenue` correspond au PNB si applicable. Respecter la comparabilité des exercices et les opérations sur titres.

## Fonctionnalités
Marché filtrable, favoris, exports CSV; analyse technique avec MM20/50/100/200, RSI14, MACD, bandes de Bollinger et volumes; fondamentaux par exercice; comparatif sectoriel avec médiane et graphique; screener; simulateur de budget et dividendes; PWA et cache des fichiers statiques.

## Limites importantes
- Aucun flux temps réel n'est fourni. La date de mise à jour de `data.json` n'est pas une date de cotation.
- Les ratios existants ne sont pas certifiés; le score est une règle illustrative, pas une recommandation.
- Les fondamentaux et les historiques vérifiés ne sont pas fournis. Les modules correspondants affichent N/D jusqu'à leur import.
- Le simulateur n'intègre pas les frais fixes, la fiscalité ni les coûts spécifiques des SGI.
- La PWA utilise une stratégie réseau d'abord pour les fichiers JSON, puis le cache si disponible.

## Automatisation GitHub Actions
- Placer `update_brvm.py` à la racine du dépôt.
- Placer `update.yml` dans `.github/workflows/update.yml` (et supprimer l'ancien workflow qui écrirait les mêmes fichiers).
- Le workflow est planifié à **18:30 UTC du lundi au vendredi**, et peut être lancé avec **Actions > Actualisation BRVM V3 > Run workflow**. Les exécutions planifiées GitHub peuvent être retardées.
- Le script lit les tableaux HTML BRVM en reconnaissant les intitulés de colonnes, sans supposer leur position. **Ce parseur est à valider sur le HTML réel de la BRVM** : un changement de site peut nécessiter un ajustement. Si moins de 20 cours sont reconnus, le workflow échoue sans remplacer les cours.
- Une observation par jour UTC est ajoutée à `history.json` si le site retourne suffisamment de cours. **La date est celle de la collecte, pas une date de séance certifiée**. Les jours fériés et les séances sans changement peuvent nécessiter un calendrier de marché pour éviter les doublons.
- Les valeurs PER et rendement déjà présentes dans `data.json` sont conservées **sans validation**; aucun PER/ROE/dividende n'est inventé.
- Pour alimenter les fondamentaux, ajouter au CSV `fundamentals_verified.csv` une ligne par action et exercice, avec une **source officielle** dans la colonne `source`. Les cellules vides restent N/D. Le workflow synchronise ensuite `fundamentals.json`.
- Vérifier dans Settings > Actions > General que `GITHUB_TOKEN` possède l'autorisation d'écriture. La branche publiée par GitHub Pages doit contenir les fichiers JSON.
- Pour obtenir immédiatement MM200, il faut importer un historique officiel daté d'au moins 200 séances : le workflow accumule progressivement les observations mais ne récupère pas rétrospectivement 200 cours.
