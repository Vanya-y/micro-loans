"""Read only local synthetic mail on the machine hosting the demo."""
import sys
from hashlib import sha256
from pathlib import Path
email = sys.argv[1].lower().strip()
print(Path(".local/mail",sha256(email.encode()).hexdigest()+".txt").read_text())
