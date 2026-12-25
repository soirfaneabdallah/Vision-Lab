"""Point d'entrée historique conservé pour compatibilité.

Le lancement officiel est désormais centralisé dans main.py afin d'éviter
deux initialisations Qt et deux identités d'application différentes.
"""

import multiprocessing

from main import main


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
