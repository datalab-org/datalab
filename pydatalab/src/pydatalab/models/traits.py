from typing import TYPE_CHECKING, Any

from pydantic import AliasChoices, ConfigDict, Field, field_validator, model_validator

from pydatalab.models.people import GroupReference, PersonReference
from pydatalab.models.utils import (
    BaseModel,
    Constituent,
    EntryReference,
    PyObjectId,
)

if TYPE_CHECKING:
    pass

__all__ = (
    "HasOwner",
    "HasRevisionControl",
    "IsCollectable",
    "HasSynthesisInfo",
    "HasSubstanceInfo",
    "HasLocation",
    "HasTags",
    "HasPublications",
    "Publication",
)


class HasOwner(BaseModel):
    """Trait mixin for models that record who created them and which groups can access them."""

    creator_ids: list[PyObjectId] = Field([])
    """The database IDs of the user(s) who created the item."""

    creators: list[PersonReference] | None = Field(None)
    """Inlined info for the people associated with this item."""

    group_ids: list[PyObjectId] = Field([])
    """The database IDs of the group(s) that have read-access to this item."""

    groups: list[GroupReference] | None = Field(None)
    """Inlined info for the groups with access to this item."""


class HasTags(BaseModel):
    """Trait mixin for models that can be annotated with tags.

    Note: this mixin only provides the stored `tags` field and its coercion.
    Inlining current tag names for display (and dropping references to deleted
    tags) is a read-time concern handled by
    `pydatalab.mongo.resolve_tags_for_docs`, which each entity's read path must
    call explicitly on the docs it returns.
    """

    tags: list[EntryReference] = Field(default_factory=list)
    """Tags applied to this entry: references to `tags` entries (by
    `immutable_id`)."""

    @field_validator("tags", mode="before")
    @classmethod
    def coerce_tags(cls, v):
        """Coerce raw tag entries into references and de-duplicate.

        A mapping carrying an `immutable_id` becomes an `EntryReference` of type
        ``tags``. References are de-duplicated by `immutable_id`.
        """
        if v is None:
            return []
        if not isinstance(v, list):
            raise ValueError("`tags` must be a list")

        coerced: list = []
        seen_refs: set[PyObjectId | None] = set()

        for tag in v:
            if isinstance(tag, EntryReference):
                if tag.immutable_id not in seen_refs:
                    seen_refs.add(tag.immutable_id)
                    coerced.append(tag)
                continue

            if isinstance(tag, dict) and tag.get("immutable_id") is not None:
                data = dict(tag)
                data.setdefault("type", "tags")
                ref = EntryReference(**data)
                if ref.immutable_id not in seen_refs:
                    seen_refs.add(ref.immutable_id)
                    coerced.append(ref)
                continue

            raise ValueError(f"Invalid tag entry: {tag!r}")

        return coerced


class HasRevisionControl(BaseModel):
    """Trait mixin for models that track a revision history of their own state."""

    revision: int = 1
    """The revision number of the entry."""

    revisions: dict[int, Any] | None = None
    """An optional mapping from old revision numbers to the model state at that revision."""

    version: int = 1
    """The version number used by the version control system for tracking snapshots."""


class CollectionReference(BaseModel):
    """A reference to a collection, used for inlining collection info within other models."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    immutable_id: PyObjectId = Field(alias="_id")
    """The immutable ID of the collection."""


class IsCollectable(BaseModel):
    """Trait mixin for models that can be
    added to collections.
    """

    collections: list[CollectionReference] = Field(default_factory=list)
    """Inlined info for the collections associated with this item."""

    @model_validator(mode="after")
    def add_missing_collection_relationships(self):
        from pydatalab.models.relationships import TypedRelationship

        if self.collections is not None:
            new_ids = {coll.immutable_id for coll in self.collections}
            existing_collection_relationship_ids = {
                relationship.immutable_id
                for relationship in self.relationships
                if relationship.type == "collections"
            }

            for collection in self.collections:
                if collection.immutable_id not in existing_collection_relationship_ids:
                    relationship = TypedRelationship(
                        relation=None,
                        immutable_id=collection.immutable_id,
                        type="collections",
                        description="Is a member of",
                    )
                    self.relationships.append(relationship)

            self.relationships = [
                d
                for d in self.relationships
                if d.type != "collections" or d.immutable_id in new_ids
            ]

        if len([d for d in self.relationships if d.type == "collections"]) != len(self.collections):
            raise RuntimeError("Relationships and collections mismatch")

        return self


class HasSynthesisInfo(BaseModel):
    """Trait mixin for models that have synthesis information."""

    synthesis_constituents: list[Constituent] = Field(
        default_factory=list,
        json_schema_extra={
            "datalab_relationship": {"relation": "parent", "description": "Is a constituent of"}
        },
    )
    """A list of references to constituent materials giving the amount and relevant inlined details of consituent items."""

    synthesis_description: str | None = None
    """Free-text details of the procedure applied to synthesise the sample"""


class HasSubstanceInfo(BaseModel):
    """Trait mixin for models that have substance information."""

    chemform: str | None = Field(
        None,
        examples=["Na3P", "Na<sub>3</sub>P", "LiNiO2@C", "Na3+xP", "LiNi1/3Co0.1Mn0.1O2"],
        json_schema_extra={"datalab_include_field_in_summary": True},
    )
    """A string representation of the chemical formula or composition associated with this sample.

    The representation is relatively free-form; clients are expected parse and interpret HTML markup for subscripts
    and accept unicode characters for greek letters.

    """

    smiles: str | None = Field(
        None,
        validation_alias=AliasChoices("smiles_representation", "SMILES"),
        json_schema_extra={"datalab_include_field_in_summary": True},
    )
    """A SMILES string representation of the chemical structure associated with this sample."""

    inchi: str | None = Field(None, json_schema_extra={"datalab_include_field_in_summary": False})
    """An International Chemical Identifier (InChI) string representation of chemicals/molecules associated with this sample."""

    inchi_key: str | None = Field(
        None, json_schema_extra={"datalab_include_field_in_summary": True}
    )
    """A unique key derived from the InChI."""

    GHS_codes: str | None = Field(
        None,
        alias="GHS H-codes",
        examples=["H224", "H303, H316, H319"],
        json_schema_extra={"datalab_include_field_in_summary": True},
    )
    """A string describing any GHS hazard codes associated with this item. See https://pubchem.ncbi.nlm.nih.gov/ghs/ for code definitions."""

    molar_mass: float | None = Field(
        None,
        alias="Molecular Weight",
        validate_default=True,
        json_schema_extra={"datalab_include_field_in_summary": True},
    )
    """Mass per formula unit, in g/mol."""

    CAS: str | None = Field(
        None,
        alias="Substance CAS",
        json_schema_extra={"datalab_include_field_in_summary": True},
    )
    """The CAS Registry Number for the substance described by this entry."""

    @field_validator("molar_mass", mode="before")
    @classmethod
    def add_molar_mass(cls, v, info):
        """Fill in the molar mass if not already set and a chemical formula is provided."""
        from periodictable import formula

        chemform = info.data.get("chemform")
        if v is None and chemform:
            try:
                return formula(chemform).mass
            except Exception:
                return None

        return v


class HasLocation(BaseModel):
    location: str | None = Field(None, json_schema_extra={"datalab_include_field_in_summary": True})
    """The place where the item is located."""


class PublicationAuthor(BaseModel):
    """An author of a publication: a person, or an organisation with only a `name`."""

    family: str | None = None
    """The author's family name."""

    given: str | None = None
    """The author's given name(s) or initials."""

    name: str | None = None
    """The full name, where it is not split into family and given names (e.g., organisations)."""


class Publication(BaseModel):
    """The bibliographic details of a publication (article, preprint, dataset, book, ...),
    as a subset of the fields of [CSL-JSON](https://citationstyles.org/), the format in
    which they can be retrieved for any DOI from https://doi.org.
    """

    doi: str
    """The digital object identifier (DOI) of the publication, e.g., `10.1000/abc`."""

    title: str | None = None
    """The title of the publication."""

    authors: list[PublicationAuthor] = Field(default_factory=list)
    """The authors of the publication, in order (CSL `author`)."""

    container_title: str | None = None
    """The journal, book or repository in which it was published (CSL `container-title`)."""

    year: int | None = None
    """The year of publication (from CSL `issued`)."""

    volume: str | None = None
    """The volume of the journal or book."""

    issue: str | None = None
    """The issue of the journal."""

    page: str | None = None
    """The page range or article number."""

    source: str | None = None
    """The service these details were retrieved from, e.g., `Crossref` or `doi.org`."""


class HasPublications(BaseModel):
    """Trait mixin for models that can be linked to the publications that report them."""

    publications: list[Publication] = Field(default_factory=list)
    """The publications (articles, preprints, datasets, ...) associated with this item."""
