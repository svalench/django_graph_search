from django.db import models


class Department(models.Model):
    name = models.CharField(max_length=60, unique=True)


class Tag(models.Model):
    name = models.CharField(max_length=60, unique=True)

    class Meta:
        ordering = ["name"]


class Product(models.Model):
    sku = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=160, unique=True)
    description = models.CharField(max_length=240)
    department = models.ForeignKey(Department, on_delete=models.CASCADE)
    tags = models.ManyToManyField(Tag)
    price = models.PositiveIntegerField()
    kind = models.CharField(max_length=64)
    color = models.CharField(max_length=32)
    # Materialized once from the same resolver used to build the vector index.
    search_text = models.TextField()
