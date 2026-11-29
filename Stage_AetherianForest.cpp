class UStage_AetherianForest_C : public URivalsStageData
{
public:
    FName StageName = FName("Aetherian Forest");
    TArray<FName> StageSkinNames = {
        FName("Aetherian Forest")
    };
    TArray<struct FRivalsPlatformData> PlatformData = {
        {
            "PlatformLocation": FVector2D(0, 0),
            "RelativeVertices": {
                FVector2D(-640, 0),
                FVector2D(640, 0),
                FVector2D(640, -2000),
                FVector2D(-640, -2000)
            },
            "Solid": true,
            "CanDropThrough": false,
            "LeftLedgeVertexIndices": {
                0
            },
            "RightLedgeVertexIndices": {
                1
            },
            "PrimaryPlatform": true,
            "Windows": {},
            "ResetOnEnd": true,
            "CustomPlatformClass": nullptr
        },
        {
            "PlatformLocation": FVector2D(0, 250),
            "RelativeVertices": {
                FVector2D(-160, 0),
                FVector2D(160, 0)
            },
            "Solid": false,
            "CanDropThrough": true,
            "LeftLedgeVertexIndices": {},
            "RightLedgeVertexIndices": {},
            "PrimaryPlatform": false,
            "Windows": {
                {
                    "StringTableKey": "Start",
                    "WindowLength": 120,
                    "NextWindowStringTableKey": "First Idle",
                    "Velocity": FVector2D(0, 0),
                    "EaseVelocityToNextWindow": false,
                    "Active": true
                },
                {
                    "StringTableKey": "First Idle",
                    "WindowLength": 59,
                    "NextWindowStringTableKey": "Movement Start",
                    "Velocity": FVector2D(0, 0),
                    "EaseVelocityToNextWindow": false,
                    "Active": true
                },
                {
                    "StringTableKey": "Movement Start",
                    "WindowLength": 1,
                    "NextWindowStringTableKey": "Move Right",
                    "Velocity": FVector2D(-3.2, 0),
                    "EaseVelocityToNextWindow": false,
                    "Active": true
                },
                {
                    "StringTableKey": "Move Right",
                    "WindowLength": 150,
                    "NextWindowStringTableKey": "Stop Right",
                    "Velocity": FVector2D(6.4, 0),
                    "EaseVelocityToNextWindow": true,
                    "Active": true
                },
                {
                    "StringTableKey": "Stop Right",
                    "WindowLength": 1,
                    "NextWindowStringTableKey": "Idle Right",
                    "Velocity": FVector2D(0, 3.5),
                    "EaseVelocityToNextWindow": false,
                    "Active": true
                },
                {
                    "StringTableKey": "Idle Right",
                    "WindowLength": 29,
                    "NextWindowStringTableKey": "Fall Right",
                    "Velocity": FVector2D(0, 0),
                    "EaseVelocityToNextWindow": false,
                    "Active": true
                },
                {
                    "StringTableKey": "Fall Right",
                    "WindowLength": 150,
                    "NextWindowStringTableKey": "Move Left",
                    "Velocity": FVector2D(0, -3.5),
                    "EaseVelocityToNextWindow": true,
                    "Active": true
                },
                {
                    "StringTableKey": "Move Left",
                    "WindowLength": 150,
                    "NextWindowStringTableKey": "Stop Left",
                    "Velocity": FVector2D(-6.4, 0),
                    "EaseVelocityToNextWindow": true,
                    "Active": true
                },
                {
                    "StringTableKey": "Stop Left",
                    "WindowLength": 1,
                    "NextWindowStringTableKey": "Idle Left",
                    "Velocity": FVector2D(0, 3.5),
                    "EaseVelocityToNextWindow": false,
                    "Active": true
                },
                {
                    "StringTableKey": "Idle Left",
                    "WindowLength": 29,
                    "NextWindowStringTableKey": "Fall Left",
                    "Velocity": FVector2D(0, 0),
                    "EaseVelocityToNextWindow": false,
                    "Active": true
                },
                {
                    "StringTableKey": "Fall Left",
                    "WindowLength": 150,
                    "NextWindowStringTableKey": "Move Right",
                    "Velocity": FVector2D(0, -3.5),
                    "EaseVelocityToNextWindow": true,
                    "Active": true
                }
            },
            "ResetOnEnd": true,
            "CustomPlatformClass": nullptr
        }
    };
    float SideBlastzoneXPos = 2020;
    float TopBlastzoneZPos = 2180;
    float BottomBlastzoneZPos = -1315;
    float RespawnZPos = 600;
    TArray<struct FVector2D> SpawnLocations = {
        FVector2D(-540, 0),
        FVector2D(540, 0),
        FVector2D(-270, 0),
        FVector2D(270, 0)
    };
    enum StagePickType = EStagePickType::Starter;
    enum StageType = EStageType::Competitive;
    class UBlueprintGeneratedClass* DoublesOverrideStageData = "BlueprintGeneratedClass'Rivals2/Content/Maps/GameplayLevels/ForestUnderstory/Stage_ForestUnderstory.Stage_ForestUnderstory_C'";
    bool ExcludeFromBuild = false;
    FText Name = FText("Aetherian Forest");
    enum Rarity = ERivalsSkinRarity::Default;
};