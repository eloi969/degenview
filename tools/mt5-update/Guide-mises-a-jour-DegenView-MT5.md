# Mettre DegenView MT5 à jour

[![Statut des tests Windows sur main](https://github.com/eloi969/degenview/actions/workflows/mt5-update-windows.yml/badge.svg?branch=main&event=push)](https://github.com/eloi969/degenview/actions/workflows/mt5-update-windows.yml?query=branch%3Amain)

Placez les trois fichiers de ce dossier à côté de votre lanceur `Lancer-DegenView-MT5.ps1`. L’outil suppose une installation locale DegenView MT5 avec un dépôt source, un binaire et un profil par version. Double-cliquez ensuite sur **Mettre-a-jour-DegenView-MT5.cmd**.

1. Choisissez **1 — Préparer la dernière version officielle**. Vous pouvez continuer à utiliser DegenView pendant cette étape. L’outil fusionne le code officiel avec votre version MT5 dans un nouveau dossier, compile le résultat et lance les tests. Il vérifie également le COT sur ZW=F et NAS100, dont le contrat NQ (209742) en mode Auto.
2. Quand l’outil indique que la version est prête, **fermez DegenView normalement et laissez MetaTrader 5 ouvert**. Choisissez **2 — Installer la version préparée**. L’outil sauvegarde le profil actuel, le copie pour la nouvelle version, met à jour le raccourci habituel et confirme le démarrage de DegenView. Les scripts, mises en page et réglages proviennent du profil actuel au moment de la bascule.
3. Vérifiez vos graphiques habituels. Le COT se vérifie en journalier sur ZW=F et NAS100. Le panneau Forex Factory se vérifie sur NAS100 dans les paramètres du graphique. L’option **4 — Vérifier la version active** contrôle l’intégrité du profil et la fraîcheur de l’export natif Fusion Markets MT5.

Le menu peut être fermé entre la préparation et l’installation. La préparation utilise Git, Python 3, Rust et les outils Visual Studio C++ x64 déjà utilisés sur cette machine. Elle peut télécharger les dépendances manquantes et durer plusieurs minutes.

## Conflit Git ou échec d’un test

La préparation s’arrête dans la copie de travail de la nouvelle version. Le raccourci et le profil actifs continuent à servir.

- Si Git signale un conflit, ouvrez le dossier indiqué dans VS Code, puis ouvrez **Contrôle de code source** pour voir les fichiers à fusionner. Dans l’éditeur de fusion, **Actuel** désigne votre adaptation MT5 et **Entrant** désigne la nouvelle version officielle. Combinez les changements nécessaires dans chaque fichier. Par exemple, un nouveau réglage officiel du graphique peut coexister avec un réglage ajouté localement dans le même bloc.
- Enregistrez les fichiers, ajoutez chaque résolution à l’index, puis validez le commit de fusion. Si Git demande un nom ou un e-mail, configurez l’identité dans ce dépôt. Relancez ensuite **1 — Préparer**. Si une version plus récente est parue entre-temps, ciblez celle dont vous venez de résoudre la fusion depuis PowerShell.

  ```powershell
  .\Mettre-a-jour-DegenView-MT5.cmd preparer 0.6.0-rc.50
  ```

- Si un test échoue, son message indique le point à corriger. Une fois la correction enregistrée dans le dépôt de la nouvelle version, relancez la préparation pour reconstruire et retester. Vous pouvez quitter le menu et demander de l’aide en indiquant le dossier et le message exact.
- Si l’installation signale un dossier de profil existant dont l’origine est inconnue, vérifiez-en le contenu. Vous pouvez lui donner un autre nom pour l’archiver, puis relancer l’installation afin de créer une nouvelle copie du profil actif.

## Revenir à la version précédente

Fermez DegenView et choisissez **3 — Revenir à la version précédente**. Le raccourci habituel rouvre alors le profil antérieur. Chaque version conserve son propre profil. Les modifications réalisées depuis la bascule restent dans le profil sur lequel vous les avez faites.

Pour revenir ensuite à la version plus récente, fermez DegenView et choisissez **2 — Installer**. L’outil propose de rouvrir le profil déjà migré. À partir de la rc.49 actuelle, vous pouvez également utiliser le raccourci **DegenView MT5 - Retour rc.48** déjà présent dans le dossier.

## Tests Windows avant de fusionner une PR

Pour toute PR vers `main`, le workflow **MT5 updater (Windows)** examine les fichiers modifiés.

- Si la PR touche `tools/mt5-update/` (guide compris) ou `.github/workflows/mt5-update-windows.yml`, la tâche **Run MT5 updater tests on Windows** vérifie le lanceur, la sauvegarde et le retour arrière avec des données fictives.
- Si la PR touche seulement des fichiers hors de ce périmètre, la tâche Windows est **ignorée**. Le contrôle **MT5 updater gate** doit quand même réussir après la vérification des fichiers.

Les tests Windows se lancent aussi après un push qui touche ces chemins et lors d’un lancement manuel depuis l’onglet **Actions**.

### Vérifier le contrôle requis

1. Sur la PR, ouvrez l’onglet **Checks** et sélectionnez l’exécution **MT5 updater (Windows)** correspondant au dernier commit de la PR.
2. Repérez **MT5 updater gate**. Pour une PR qui touche l’outil, attendez que la tâche Windows réussisse, puis vérifiez que le contrôle requis passe au vert. Pour une PR hors périmètre, la tâche Windows peut être indiquée comme **Skipped** et le contrôle requis doit quand même être vert.
3. Avant de fusionner, confirmez que **MT5 updater gate** est marqué **Successful**. S’il est en attente, attendez la fin de l’exécution. S’il a échoué, ouvrez les journaux de la tâche en échec, corrigez le problème et vérifiez la nouvelle exécution.
