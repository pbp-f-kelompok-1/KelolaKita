import re
from pathlib import Path

from PIL import Image, UnidentifiedImageError
from django.core.exceptions import ValidationError
from django.db import models
from django.core.validators import MinValueValidator
from django.templatetags.static import static
from django.utils import timezone
from django.utils.text import slugify

from Location.models import Location

ARTICLE_IMAGE_MAX_BYTES = 5 * 1024 * 1024
ARTICLE_IMAGE_MIN_WIDTH = 800
ARTICLE_IMAGE_MIN_HEIGHT = 450
ARTICLE_IMAGE_FORMATS = {"JPEG", "PNG", "WEBP"}
ARTICLE_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
ARTICLE_IMAGE_PLACEHOLDER = "images/education/articles/article-fallback.webp"
EVENT_IMAGE_PLACEHOLDER = "images/education/agenda-fallback.webp"
DISTRIBUTION_IMAGE_PLACEHOLDER = "images/education/penyaluran-fallback.webp"
ARTICLE_DEMO_COVERS = {
    f"pts2026-edu-art-{index:03d}": f"images/education/articles/pts/{index:03d}.webp"
    for index in range(1, 51)
}

ARTICLE_PUBLISHED_COVERS = {
    "cek-cepat-barang-layak-pakai-atau-perlu-diperbaiki": "barang-layak-pakai.jpg",
    "7-jenis-plastik-dan-ke-mana-harus-membawanya": "plastik-rumah-tangga.jpg",
    "pentingnya-membuang-sampah-pada-tempatnya": "belanja-pasar-reusable.jpg",
}

ARTICLE_CATEGORY_LABELS = {
    "reuse": "Guna ulang",
    "reduce": "Pengurangan sampah",
}


def _read_validated_image_dimensions(image):
    """Memvalidasi ukuran file, ekstensi, dan format gambar asli lalu mengembalikan dimensinya."""
    if image.size > ARTICLE_IMAGE_MAX_BYTES:
        raise ValidationError("Ukuran file gambar maksimal 5 MB.")

    if Path(image.name).suffix.lower() not in ARTICLE_IMAGE_EXTENSIONS:
        raise ValidationError("Format gambar harus berupa JPG, PNG, atau WebP.")

    try:
        with Image.open(image) as opened:
            image_format = opened.format
            dimensions = opened.size
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise ValidationError("File gambar tidak dapat dibaca.")
    finally:
        image.seek(0)

    if image_format not in ARTICLE_IMAGE_FORMATS:
        raise ValidationError("Format gambar harus berupa JPG, PNG, atau WebP.")

    return dimensions


def validate_article_image(image):
    """Memvalidasi ukuran, ekstensi, format asli, dan dimensi gambar sampul."""
    width, height = _read_validated_image_dimensions(image)
    if width < ARTICLE_IMAGE_MIN_WIDTH or height < ARTICLE_IMAGE_MIN_HEIGHT:
        raise ValidationError(
            "Gambar harus berukuran minimal 800 × 450 piksel."
        )


def validate_education_media_image(image):
    """Memvalidasi foto pendukung agenda/penyaluran tanpa batasan resolusi minimum."""
    _read_validated_image_dimensions(image)


def _media_cover(image_field, available, fallback_path, photo_alt, fallback_alt):
    if available:
        return {"src": image_field.url, "alt": photo_alt}
    return {"src": static(fallback_path), "alt": fallback_alt}


class ArticleQuerySet(models.QuerySet):
    def published(self):
        """Mengembalikan artikel terbit yang waktu publikasinya sudah lewat."""
        return self.filter(is_published=True, published_at__lte=timezone.now())


class Article(models.Model):
    class Category(models.TextChoices):
        panduan = "panduan", "Panduan"
        reuse = "reuse", "Reuse"
        reduce = "reduce", "Reduce"
        kebiasaan = "kebiasaan", "Kebiasaan"

    title = models.CharField(max_length=200)
    slug = models.SlugField(max_length=220, unique=True, blank=True)
    summary = models.CharField(max_length=300)
    body = models.TextField()
    category = models.CharField(max_length=20, choices=Category.choices, default=Category.panduan)
    image = models.ImageField(
        upload_to="education/articles/%Y/%m/",
        blank=True,
        null=True,
        validators=[validate_article_image],
    )
    is_published = models.BooleanField(default=False)
    published_at = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = ArticleQuerySet.as_manager()

    class Meta:
        ordering = ["-published_at"]
        indexes = [
            models.Index(fields=["is_published", "published_at"], name="article_pub_idx"),
        ]

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.title)[:200] or "artikel"
            slug, number = base, 2
            # shortcut: pengecekan unique constraint + retry loop belum aman
            # untuk request bersamaan.
            # Jalur peningkatan: tangani IntegrityError atau gunakan slug
            # sequence bila volume data bertambah.
            while Article.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base}-{number}"
                number += 1
            self.slug = slug
        super().save(*args, **kwargs)

    @property
    def read_minutes(self):
        return max(1, round(len(self.body.split()) / 200))

    @property
    def category_label(self):
        return ARTICLE_CATEGORY_LABELS.get(
            self.category, self.get_category_display()
        )

    @property
    def image_available(self):
        return bool(self.image) and self.image.storage.exists(self.image.name)

    @property
    def cover(self):
        """Mengembalikan URL gambar dan alt text, atau placeholder lokal.

        Pemeriksaan keberadaan file mencegah gambar rusak ketika record
        database masih ada, tetapi file sudah dihapus.
        """
        # shortcut: exists() dicek setiap akses cover (satu stat per artikel);
        # jalur peningkatan: cache hasilnya atau tambahkan kolom flag bila artikel banyak.
        if self.image_available:
            return {"src": self.image.url, "alt": f"Gambar artikel {self.title}"}
        if filename := ARTICLE_PUBLISHED_COVERS.get(self.slug):
            return {
                "src": static(f"images/education/articles/{filename}"),
                "alt": f"Gambar artikel {self.title}",
            }
        # Slug artikel demo PWS menyimpan ID seed sebelum slug judulnya.
        legacy = re.fullmatch(r"simulasi-pts-art-([0-9]{3})-[a-z0-9-]+", self.slug)
        cover_key = f"pts2026-edu-art-{legacy[1]}" if legacy else self.slug
        return {
            "src": static(ARTICLE_DEMO_COVERS.get(cover_key, ARTICLE_IMAGE_PLACEHOLDER)),
            "alt": f"Ilustrasi artikel {self.title}",
        }


class Event(models.Model):
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    start_at = models.DateTimeField()
    end_at = models.DateTimeField(null=True, blank=True)
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="events")
    image = models.ImageField(
        upload_to="education/events/%Y/%m/",
        blank=True,
        null=True,
        validators=[validate_education_media_image],
    )
    is_published = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["start_at"]
        indexes = [
            models.Index(fields=["is_published", "start_at"], name="event_pub_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(end_at__isnull=True) | models.Q(end_at__gte=models.F("start_at")),
                name="event_end_after_start",
            ),
        ]

    def __str__(self):
        return self.title

    def clean(self):
        """Menolak waktu selesai yang lebih awal daripada waktu mulai."""
        if self.start_at and self.end_at and self.end_at < self.start_at:
            raise ValidationError({"end_at": "Waktu selesai tidak boleh lebih awal daripada waktu mulai."})

    @property
    def image_available(self):
        return bool(self.image) and self.image.storage.exists(self.image.name)

    @property
    def cover(self):
        return _media_cover(
            self.image,
            self.image_available,
            EVENT_IMAGE_PLACEHOLDER,
            f"Foto agenda {self.title}",
            f"Ilustrasi agenda {self.title}",
        )


class Distribution(models.Model):
    class Status(models.TextChoices):
        planned = "planned", "Direncanakan"
        delivered = "delivered", "Tersalurkan"
        cancelled = "cancelled", "Dibatalkan"

    item_name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    quantity = models.PositiveIntegerField(default=1, validators=[MinValueValidator(1)])
    destination = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="distributions")
    image = models.ImageField(
        upload_to="education/distributions/%Y/%m/",
        blank=True,
        null=True,
        validators=[validate_education_media_image],
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.planned)
    distributed_at = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(quantity__gte=1),
                name="distribution_quantity_gte_1",
            ),
        ]

    def __str__(self):
        return f"{self.item_name} -> {self.destination}"

    def clean(self):
        """Menegakkan aturan tujuan penyaluran dan tanggal status tersalurkan."""
        errors = {}
        if self.destination_id and self.destination.category not in (
            Location.Category.panti_asuhan,
            Location.Category.komunitas,
        ):
            errors["destination"] = "Tujuan penyaluran harus berupa panti asuhan atau komunitas."
        if self.status == self.Status.delivered and not self.distributed_at:
            errors["distributed_at"] = "Tanggal penyaluran wajib diisi untuk status Tersalurkan."
        if errors:
            raise ValidationError(errors)

    @property
    def image_available(self):
        return bool(self.image) and self.image.storage.exists(self.image.name)

    @property
    def cover(self):
        return _media_cover(
            self.image,
            self.image_available,
            DISTRIBUTION_IMAGE_PLACEHOLDER,
            f"Foto penyaluran {self.item_name}",
            f"Ilustrasi penyaluran {self.item_name}",
        )
