"""
Processeur de fichiers pour My AI
Gère l'importation et le traitement de documents PDF, DOCX, Excel, CSV, etc.
"""

import json
from pathlib import Path
from typing import Any, Dict

import docx
import pdfplumber

try:
    from pypdf import PdfReader  # successeur de PyPDF2, arrêté en 3.0.1 (2022)
except ImportError:  # repli absent : PyMuPDF, puis pdfplumber, lisent les PDF
    PdfReader = None

try:
    from processors.excel_processor import ExcelProcessor as _ExcelProc
    _excel_proc = _ExcelProc()
except Exception:
    _excel_proc = None

try:
    from processors.pptx_processor import PPTXProcessor as _PptxProc
    _pptx_proc = _PptxProc()
except Exception:
    _pptx_proc = None

try:
    from processors.ocr import MISSING_OCR_HINT, ocr_available
    from processors.pdf_processor import PDFProcessor as _PdfProc
    _pdf_proc = _PdfProc()
except Exception:
    _pdf_proc = None


class FileProcessor:
    """Processeur de fichiers pour documents"""

    def __init__(self):
        # Extensions texte/code lues comme du texte brut (UTF-8 + fallback latin-1).
        # Alignées avec processors/code_processor.py et vscode_extension/workspaceBridge.ts.
        self.text_extensions = {
            ".txt", ".md", ".rst", ".log",
            ".py", ".pyw",
            ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx",
            ".html", ".htm", ".css", ".scss", ".sass", ".less",
            ".xml", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".conf", ".env",
            ".sh", ".bash", ".zsh", ".bat", ".cmd", ".ps1",
            ".c", ".h", ".cpp", ".hpp", ".cc", ".hh", ".cs",
            ".java", ".kt", ".kts", ".scala",
            ".go", ".rs", ".rb", ".php", ".pl", ".lua", ".r",
            ".sql", ".graphql", ".gql",
            ".vue", ".svelte", ".dart", ".swift", ".m", ".mm",
            ".dockerfile", ".gitignore", ".editorconfig",
        }
        # Extensions traitées par des processeurs spécialisés
        self.binary_extensions = {".pdf", ".docx", ".xlsx", ".xls", ".csv", ".pptx"}
        self.supported_extensions = list(
            self.text_extensions | self.binary_extensions | {".json"}
        )

    def process_file(self, file_path: str) -> Dict[str, Any]:
        """Traite un fichier et retourne son contenu"""
        try:
            path = Path(file_path)

            if not path.exists():
                return {"error": f"Fichier non trouvé: {file_path}"}

            extension = path.suffix.lower()

            if extension == ".json":
                return self._process_json_file(path)
            elif extension == ".pdf":
                return self._process_pdf_file(path)
            elif extension == ".docx":
                return self._process_docx_file(path)
            elif extension == ".pptx":
                return self._process_pptx_file(path)
            elif extension in (".xlsx", ".xls", ".csv"):
                return self._process_excel_file(path)
            elif extension in self.text_extensions:
                return self._process_text_file(path)
            else:
                return {"error": f"Type de fichier non supporté: {extension}"}

        except (OSError, UnicodeDecodeError, ValueError) as e:
            return {"error": f"Erreur lors du traitement: {str(e)}"}

    def _process_text_file(self, path: Path) -> Dict[str, Any]:
        """Traite un fichier texte"""
        try:
            with open(path, "r", encoding="utf-8") as f:
                content = f.read()

            return {
                "type": "text",
                "name": path.name,
                "content": content,
                "size": len(content),
                "lines": content.count("\n") + 1,
            }
        except UnicodeDecodeError:
            # Essayer avec d'autres encodages
            try:
                with open(path, "r", encoding="latin-1") as f:
                    content = f.read()
                return {
                    "type": "text",
                    "name": path.name,
                    "content": content,
                    "size": len(content),
                    "lines": content.count("\n") + 1,
                    "encoding": "latin-1",
                }
            except (OSError, UnicodeDecodeError) as e:
                return {"error": f"Impossible de lire le fichier: {str(e)}"}

    def _process_json_file(self, path: Path) -> Dict[str, Any]:
        """Traite un fichier JSON"""
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)

            return {
                "type": "json",
                "name": path.name,
                "content": json.dumps(data, indent=2, ensure_ascii=False),
                "data": data,
                "size": path.stat().st_size,
            }
        except json.JSONDecodeError as e:
            return {"error": f"Erreur JSON: {str(e)}"}
        except OSError as e:
            return {"error": f"Erreur d'accès au fichier JSON: {str(e)}"}

    def _process_pdf_file(self, path: Path) -> Dict[str, Any]:
        """Traite un fichier PDF : PDFProcessor (PyMuPDF, OCR des pages scannées),
        sinon pypdf ou pdfplumber"""
        if _pdf_proc is not None:
            result = _pdf_proc.read_pdf(str(path))
            if result.get("success"):
                content = result["content"]["text"]
                if not content.strip() and not ocr_available():
                    return {"error": MISSING_OCR_HINT}
                return {
                    "type": "pdf",
                    "name": path.name,
                    "content": content,
                    "pages": result["content"]["page_count"],
                    "size": len(content),
                    "extractor": result["file_info"]["processor"],
                    "ocr_pages": result["file_info"].get("ocr_pages", 0),
                }

        try:
            # Essayer avec pypdf
            try:
                return self._extract_pdf_pypdf(path)
            except ImportError:
                pass

            # Essayer avec pdfplumber
            try:
                return self._extract_pdf_pdfplumber(path)
            except ImportError:
                pass

            return {
                "error": "Aucune bibliothèque PDF disponible (pypdf ou pdfplumber requis)"
            }

        except (ImportError, OSError) as e:
            return {"error": f"Erreur PDF: {str(e)}"}

    def _process_docx_file(self, path: Path) -> Dict[str, Any]:
        """Traite un fichier DOCX (nécessite python-docx)"""
        try:
            doc = docx.Document(path)
            text_content = []

            for paragraph in doc.paragraphs:
                if paragraph.text.strip():
                    text_content.append(paragraph.text)

            content = "\n".join(text_content)

            return {
                "type": "docx",
                "name": path.name,
                "content": content,
                "paragraphs": len(text_content),
                "size": len(content),
            }

        except ImportError:
            return {"error": "python-docx requis pour les fichiers DOCX"}
        except OSError as e:
            return {"error": f"Erreur d'accès au fichier DOCX: {str(e)}"}
        except docx.opc.exceptions.PackageNotFoundError as e:
            return {"error": f"Erreur de lecture du fichier DOCX: {str(e)}"}

    def _process_pptx_file(self, path: Path) -> Dict[str, Any]:
        """Traite une présentation PowerPoint via PPTXProcessor."""
        if _pptx_proc is None:
            return {"error": "PPTXProcessor non disponible. Vérifiez processors/pptx_processor.py"}
        result = _pptx_proc.read_pptx(str(path))
        if not result.get("success"):
            return {"error": result.get("error", "Erreur inconnue PPTX")}
        content = result["content"]
        return {
            "type": "pptx",
            "name": path.name,
            "content": content["text"],
            "slides": len(content["slides"]),
            "size": len(content["text"]),
        }

    def _extract_pdf_pypdf(self, path: Path) -> Dict[str, Any]:
        """Extraction PDF avec pypdf

        Raises:
            ImportError: pypdf absent (l'appelant passe à pdfplumber)
        """
        if PdfReader is None:
            raise ImportError("pypdf")

        with open(path, "rb") as f:
            reader = PdfReader(f)
            text_content = []

            for page in reader.pages:
                text_content.append(page.extract_text())

        content = "\n".join(text_content)

        return {
            "type": "pdf",
            "name": path.name,
            "content": content,
            "pages": len(reader.pages),
            "size": len(content),
            "extractor": "pypdf",
        }

    def _extract_pdf_pdfplumber(self, path: Path) -> Dict[str, Any]:
        """Extraction PDF avec pdfplumber"""

        text_content = []

        with pdfplumber.open(path) as pdf:
            for page in pdf.pages:
                text = page.extract_text()
                if text:
                    text_content.append(text)

        content = "\n".join(text_content)

        return {
            "type": "pdf",
            "name": path.name,
            "content": content,
            "pages": len(text_content),
            "size": len(content),
            "extractor": "pdfplumber",
        }

    def _process_excel_file(self, path: Path) -> Dict[str, Any]:
        """Traite un fichier Excel ou CSV via ExcelProcessor."""
        if _excel_proc is None:
            return {"error": "ExcelProcessor non disponible. Vérifiez processors/excel_processor.py"}
        result = _excel_proc.read_excel(str(path))
        if not result.get("success"):
            return {"error": result.get("error", "Erreur inconnue Excel/CSV")}
        return {
            "type": "excel",
            "name": path.name,
            "content": result["content"],
            "sheets": result.get("sheet_names", []),
            "total_rows": result.get("total_rows", 0),
            "size": len(result["content"]),
        }

    def is_supported(self, file_path: str) -> bool:
        """Vérifie si un fichier est supporté"""
        extension = Path(file_path).suffix.lower()
        return extension in self.supported_extensions
